"""Answer composition in Hebrew, grounded only in retrieved sources.

Two modes:
  * extractive (default, free): direct line + per-coach cited passages + coverage statement.
  * synthesis (optional, paid): Claude writes the answer from the same passages. Every [S#] citation is
    checked against the passages that were actually sent. Unknown ids are removed and flagged.
"""
from __future__ import annotations

import json
import re

from .config import coach as get_coach, settings
from .search import cite_url, fmt_time, search

ATTR_HE = {
    "primary_author": "המאמן עצמו (ערוץ/כותב מאומת)",
    "brand_channel": "ערוץ מותג/תוכנית שלו. הדובר לא אומת בכל קטע",
    "guest": "הופעת אורח אצל מפרסם אחר",
    "appears": "מופיע כנראה (לפי הכותרת). לא אומת",
    "secondary": "מקור משני: צד שלישי מתאר את הגישה",
    "unverified": "ייחוס לא אומת",
    "mentioned": "רק מוזכר. לא מיוחס לו",
    "library_book": "ספר מהספרייה שלך (המחבר מצוין במפרסם, לא חבר קבינט)",
}
EVID_HE = {"research": "מחקר/סקירת מחקר", "marketing": "תוכן שיווקי", "personal_experience": "ניסיון אישי",
           "demonstration": "הדגמה", "recommendation": "המלצת מאמן", "discussion": "דיון/הסבר"}
MMA_RX = re.compile(r"mma|ספרינג|ספארינג|קרב|לחימה|לו\"ז|לו״ז|שבוע שלי|אצלי|בשבילי|עבורי|לשלב", re.I)
COMPARE_RX = re.compile(r"הבדל|להשוות|השוואה|לעומת|מול|vs\.?|versus|compare", re.I)


def _excerpt(text: str, terms: list[str], n: int = 45) -> str:
    words = text.split()
    tl = [t.split()[0] for t in terms]
    idx = next((i for i, w in enumerate(words) if any(t in w.lower() for t in tl)), 0)
    s = max(0, idx - 12)
    ex = " ".join(words[s:s + n])
    return ("…" if s else "") + ex + ("…" if s + n < len(words) else "")


def _loc(p: dict) -> str:
    if p.get("start_sec") is not None:
        return f"{fmt_time(p['start_sec'])}–{fmt_time(p['end_sec'])}"
    return p.get("locator") or ""


def _profile_gaps() -> list[str]:
    prof = settings()["user_profile"]
    asks = {"mma_sessions_per_week": "כמה אימוני MMA בשבוע, ומה העצימות שלהם?",
            "sparring_days": "באילו ימים יש ספרינג?",
            "strength_days_per_week": "כמה ימי כוח אתה מתכנן?",
            "goal": "מה המטרה העיקרית: כוח מרבי, מסת שריר, או ביצועים בקרב?",
            "equipment": "איזה ציוד זמין לך?"}
    return [q for k, q in asks.items() if prof.get(k) in (None, [], "")]


def answer(con, q: str, coach_ids=None, use_llm: bool | None = None, **filters) -> dict:
    r = search(con, q, coach_ids=coach_ids, **filters)
    sources = []
    for i, p in enumerate(r["passages"], 1):
        sources.append({
            "sid": f"S{i}", "item_id": p["item_id"], "coach": p["coach"], "coach_name": get_coach(p["coach"])["name"],
            "title": p["title"], "publisher": p["publisher"], "date": p["published_at"], "url": cite_url(p),
            "loc": _loc(p), "attribution": p["attribution"], "attribution_he": ATTR_HE.get(p["attribution"], p["attribution"]),
            "evidence": EVID_HE.get(p["evidence_type"], p["evidence_type"]), "flags": p["flags"], "promo": bool(p["promo"]),
            "excerpt": _excerpt(p["text"], r["terms"]), "text": p["text"], "tags": p["tags"],
        })
    out = {"question": q, "coaches": r["coaches"], "terms": r["terms"], "sources": sources,
           "metadata_hits": [{"item_id": m["id"], "coach": m["coach"], "title": m["title"], "url": m["canonical_url"],
                              "publisher": m["publisher"], "date": m["published_at"], "status": m["process_status"],
                              "access": m["access_status"], "attribution_he": ATTR_HE.get(m["attribution"], m["attribution"])}
                             for m in r["metadata_hits"]],
           "weak_hits": [{"title": w.get("title"), "url": w.get("canonical_url"), "coach": w.get("coach"),
                          "why": w.get("attribution_evidence")} for w in r["weak_hits"]],
           "needs_profile": _profile_gaps() if MMA_RX.search(q) else [],
           "mode": "extractive"}
    llm_on = settings()["llm"]["enabled"] if use_llm is None else use_llm
    if llm_on and sources:
        from .llm import synthesize
        out.update(synthesize(con, q, sources, out["needs_profile"]))
        out["mode"] = "synthesis"
    else:
        out["answer_md"] = extractive_md(out)
    return out


def extractive_md(a: dict) -> str:
    L = []
    srcs = a["sources"]
    coach_names = [get_coach(c)["name_he"] for c in a["coaches"]]
    if not srcs:
        L.append("**לא נמצא במאגר המעובד קטע שעונה על השאלה.**")
        if a["metadata_hits"]:
            L.append("\nיש פריטים שכותרתם רלוונטית, אבל התוכן שלהם עדיין לא עובד (אין תמליל או טקסט):")
            for m in a["metadata_hits"][:8]:
                L.append(f"- [{m['title']}]({m['url']}) · {m['publisher'] or ''} · {m['date'] or 'תאריך לא ידוע'} · סטטוס: `{m['status']}/{m['access']}` · {m['attribution_he']}")
            L.append("\nכדי לענות מהם צריך לעבד אותם (`process`) או לייבא תמליל ידנית (`import-file`).")
        else:
            L.append("גם בקטלוג לא נמצאו פריטים תואמים. ייתכן שהמקור עוד לא אותר, או שהמונח לא מופיע במילון ההרחבה.")
        if a["weak_hits"]:
            L.append("\nמקורות שבהם המאמן רק מוזכר (לא מיוחסים לו):")
            for w in a["weak_hits"][:4]:
                L.append(f"- [{w['title']}]({w['url']}): {w['why']}")
        return "\n".join(L)

    by_coach: dict[str, list] = {}
    for s in srcs:
        by_coach.setdefault(s["coach"], []).append(s)
    if len(by_coach) > 1 or COMPARE_RX.search(a["question"]):
        L.append(f"**השוואה לפי המקורות ({', '.join(get_coach(c)['name_he'] for c in by_coach)}):** מצאתי {len(srcs)} קטעים רלוונטיים. "
                 "זה מצב חילוץ. סיכום של מסכים/חולקים דורש מצב סינתזה, או קריאה של הקטעים למטה.")
        missing = [get_coach(c)["name_he"] for c in a["coaches"] if c not in by_coach]
        if missing:
            L.append(f"\n⚠️ אין במאגר המעובד קטע תואם עבור: {', '.join(missing)}. ההשוואה חלקית.")
    else:
        top = srcs[0]
        L.append(f"**התשובה הישירה ביותר במקורות:** {top['coach_name']}, ב\"{top['title']}\" ({top['loc']}) [{top['sid']}].")
    for cid, ss in by_coach.items():
        L.append(f"\n### {get_coach(cid)['name_he']} ({get_coach(cid)['name']})")
        for s in ss:
            warn = []
            if "speaker_unverified" in s["flags"] or "multi_speaker" in s["flags"]:
                warn.append("⚠️ דובר לא אומת")
            if "posthumous_upload" in s["flags"]:
                warn.append("⚠️ הועלה אחרי פטירתו. בדוק שזה הוא")
            if s["promo"] or s["evidence"] == "תוכן שיווקי":
                warn.append("💲 קידום מוצר")
            L.append(f"- **[{s['sid']}]** [{s['title']}]({s['url']}) · {s['loc']} · {s['date'] or ''} · {s['evidence']} · {s['attribution_he']} {' '.join(warn)}\n  > {s['excerpt']}")
    if a["needs_profile"]:
        L.append("\n**כדי להתאים את זה ללו״ז שלך חסרים פרטים:**")
        L += [f"- {q}" for q in a["needs_profile"]]
        L.append("_כל התאמה ללו״ז שלך תסומן כיישום שלי, לא כהמלצת המאמן._")
    if a["metadata_hits"]:
        L.append(f"\n_עוד {len(a['metadata_hits'])} פריטים רלוונטיים לפי כותרת, שטרם עובדו. מוצגים בתצוגת המקורות._")
    return "\n".join(L)
