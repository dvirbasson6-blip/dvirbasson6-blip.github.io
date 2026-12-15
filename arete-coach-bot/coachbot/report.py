"""Coverage report per coach × platform × year, plus source-check log. Markdown output."""
from __future__ import annotations

from .config import coaches
from .db import now

ACCESS_HE = {"accessible": "נגיש", "blocked_network": "חסום: רשת", "blocked_bot_check": "חסום: בדיקת בוט של YouTube",
             "login_required": "דורש כניסה/מנוי", "paywall": "חומת תשלום", "removed": "הוסר", "reference_only": "הפניה בלבד",
             "rate_limited": "הגבלת קצב", "unknown": "טרם נבדק", "failed": "נכשל"}


def coverage(con) -> str:
    L = [f"# דוח כיסוי: בוט הידע של ARETE", f"_נוצר: {now()}_\n",
         "מקרא: **אותרו**: פריטים בקטלוג (כולל כפילויות וחסומים). **מעובד**: יש תמליל או טקסט מאונדקס. **ממתין**: טרם עובד. "
         "**חסום**: הגישה נכשלה (הסיבה מופיעה בטבלה). **מטא בלבד**: יש כותרת וקישור בלבד. **חלש**: המאמן רק מוזכר, לא נכלל בתשובות.\n"]
    L.append("## סיכום לפי מאמן\n")
    L.append("| מאמן | אותרו | ייחוס ראשוני/מותג | אורח/מופיע | משני | חלש/נדחה | מעובד | ממתין | חסום | ללא תמליל | מטא בלבד | כפילויות | מקטעים |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for c in coaches():
        r = con.execute("""SELECT COUNT(*) n,
            SUM(attribution IN ('primary_author','brand_channel')) own,
            SUM(attribution IN ('guest','appears')) guest,
            SUM(attribution='secondary') sec,
            SUM(attribution IN ('mentioned','rejected','unverified')) weak,
            SUM(process_status='processed') proc,
            SUM(process_status IN ('pending') AND access_status NOT LIKE 'blocked%') pend,
            SUM(access_status LIKE 'blocked%' OR process_status='failed') blk,
            SUM(process_status='no_transcript') nt,
            SUM(process_status='metadata_only') meta,
            SUM(duplicate_of IS NOT NULL) dup
            FROM items WHERE coach=?""", (c["id"],)).fetchone()
        ch = con.execute("SELECT COUNT(*) FROM chunks JOIN items i ON i.id=chunks.item_id WHERE i.coach=?", (c["id"],)).fetchone()[0]
        L.append(f"| {c['name_he']} ({c['name']}) | {r['n'] or 0} | {r['own'] or 0} | {r['guest'] or 0} | {r['sec'] or 0} | {r['weak'] or 0} | "
                 f"{r['proc'] or 0} | {r['pend'] or 0} | {r['blk'] or 0} | {r['nt'] or 0} | {r['meta'] or 0} | {r['dup'] or 0} | {ch} |")

    for c in coaches():
        L.append(f"\n## {c['name_he']} ({c['name']})\n")
        if c.get("notes"):
            L.append(f"> {c['notes']}\n")
        for rej in c.get("rejected_identities", []):
            L.append(f"- ❌ זהות שנדחתה: `{rej.get('handle') or rej.get('name') or rej.get('channel_id', '?')}`: {rej['reason']}")
        for ch in c.get("channels", []):
            L.append(f"- ✅ `{ch['handle']}` ({ch['ownership']}): {ch['evidence']}")
        L.append("\n**לפי פלטפורמה וסוג:**\n")
        L.append("| פלטפורמה | סוג | אותרו | מעובד | חסום | ממתין | טווח שנים |")
        L.append("|---|---|---|---|---|---|---|")
        for r in con.execute("""SELECT platform, source_type, COUNT(*) n, SUM(process_status='processed') p,
                 SUM(access_status LIKE 'blocked%' OR process_status='failed') b, SUM(process_status='pending') w,
                 MIN(substr(published_at,1,4)) y0, MAX(substr(published_at,1,4)) y1
                 FROM items WHERE coach=? AND attribution NOT IN ('mentioned','rejected') GROUP BY 1,2 ORDER BY n DESC""", (c["id"],)):
            yr = f"{r['y0']}–{r['y1']}" if r["y0"] else "לא ידוע (חיפוש שטוח לא מחזיר תאריך)"
            L.append(f"| {r['platform']} | {r['source_type']} | {r['n']} | {r['p'] or 0} | {r['b'] or 0} | {r['w'] or 0} | {yr} |")
        yrs = con.execute("""SELECT substr(published_at,1,4) y, COUNT(*) n FROM items WHERE coach=? AND published_at IS NOT NULL
                 AND attribution NOT IN ('mentioned','rejected') GROUP BY 1 ORDER BY 1""", (c["id"],)).fetchall()
        if yrs:
            L.append("\n**לפי שנה (פריטים עם תאריך ידוע):** " + " · ".join(f"{y['y']}: {y['n']}" for y in yrs))
        L.append("\n**בדיקות מקור אחרונות:**\n")
        L.append("| מקור | נבדק | סטטוס | נמצאו | חדשים | סך ידוע | הערה |")
        L.append("|---|---|---|---|---|---|---|")
        for s in con.execute("""SELECT * FROM source_checks WHERE id IN (SELECT MAX(id) FROM source_checks WHERE coach=? GROUP BY source) ORDER BY source""", (c["id"],)):
            tk = f"{s['total_known']} ({s['total_known_from']})" if s["total_known"] else "לא ידוע"
            L.append(f"| `{s['source']}` | {s['checked_at'][:16]} | {ACCESS_HE.get(s['status'], s['status'])} | {s['found']} | {s['new']} | {tk} | {s['note'] or ''} |")
        gaps = con.execute("""SELECT access_status, process_status, gap_reason, COUNT(*) n FROM items WHERE coach=? AND process_status<>'processed'
                 AND attribution NOT IN ('mentioned','rejected') GROUP BY 1,2,3 ORDER BY n DESC LIMIT 8""", (c["id"],)).fetchall()
        if gaps:
            L.append("\n**סיבות לחוסר כיסוי:**")
            for g in gaps:
                L.append(f"- {g['n']} × `{g['process_status']}` / {ACCESS_HE.get(g['access_status'], g['access_status'])}: {g['gap_reason'] or 'טרם עובד'}")
        flags = con.execute("""SELECT SUM(flags LIKE '%posthumous_upload%') ph, SUM(flags LIKE '%speaker_unverified%' OR flags LIKE '%multi_speaker%') sp,
                 SUM(promo) pr FROM items WHERE coach=?""", (c["id"],)).fetchone()
        L.append(f"\n**דגלים:** הועלו אחרי פטירה: {flags['ph'] or 0} · דובר לא מאומת: {flags['sp'] or 0} · קידום מוצר: {flags['pr'] or 0}")

    L.append("\n## פלטפורמות שלא נסרקו אוטומטית\n")
    L.append("- **Instagram, Facebook, TikTok, X**: אין ממשק ציבורי שמאפשר לקרוא תוכן של חשבון אחר בלי התחברות, ותנאי השימוש אוסרים גריפה. "
             "אפשר לייבא ידנית: קישורים (`import-links`), או תמלילים וקבצים שהורדת כדין (`import-file`).")
    L.append("- **ספרים**: לא נסרקים. אפשר לייבא קטעים או PDF שבבעלותך.")
    return "\n".join(L)
