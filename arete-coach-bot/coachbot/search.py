"""Retrieval: FTS5 BM25 over processed chunks + catalog metadata, with Hebrew/transliteration -> English expansion.

Semantic (embedding) search is NOT enabled: it needs a downloadable model or a paid API. The expansion
glossary covers the Hebrew->English gap for the training vocabulary. Add terms in config/glossary.json.
"""
from __future__ import annotations

import json
import re

from .config import coaches, glossary

STOP = set("""the a an of to in and or for on with is are what how why which who does did do about between
מה איך למה מי של על את עם בין או גם זה זו הוא היא יש אין כל לי לו לה הם הן כמו אם כי אבל רק עוד
תראה תסביר הסבר ההבדל הבדל גישת גישה כתב אומר אמר אצל ב ל ה ו ש מ איפה איזה איזו מאמן""".split())

SOURCE_TYPES = {"video", "short", "stream", "podcast", "article", "study", "book", "program", "manual"}


def detect_coaches(q: str) -> list[str]:
    ql = q.lower()
    found = []
    for c in coaches():
        names = [a for a in c["aliases"] if len(a) >= 4 and a not in ("sbs", "coan", "כהן")] + [c["name"].lower()]
        # surname-only matches for Hebrew prefixes: ל/ב/ש/ה/ו + name (e.g. 'לנוקולס', 'שמדוז')
        if any(re.search(rf"(^|[\s\"'׳״(\-]){'[לבשהומ]?' if re.match('[א-ת]', a) else ''}{re.escape(a)}", ql) for a in names):
            found.append(c["id"])
        elif re.search(r"(^|\s)[לבשהומ]?כהן(\s|$|[?.,])", ql) and c["id"] == "coan":
            found.append("coan")  # 'כהן' alone only counts when used in the question (not in content)
    return found


def expand(q: str) -> list[str]:
    terms: list[str] = []
    ql = q.lower()
    for he, ens in sorted(glossary().items(), key=lambda kv: -len(kv[0])):
        if he.lower() in ql:
            terms += ens
            ql = ql.replace(he.lower(), " ")
    method = {t for c in coaches() for t in c.get("method_terms", [])}
    for m in sorted(method, key=len, reverse=True):  # method names (fst-7, mountain dog) are topics, not just coach names
        if m in ql:
            terms.append(m); ql = ql.replace(m, " ")
    coach_words = {w for c in coaches() for a in c["aliases"] for w in a.split()}
    for w in re.findall(r"[\w\-]+", ql):
        w = w.strip("-")
        if len(w) < 2 or w in STOP or w in coach_words:
            continue
        if re.match(r"^[לבשהומ][א-ת]{2,}$", w) and w[1:] in glossary():
            terms += glossary()[w[1:]]
        elif re.match("[a-z0-9]", w):
            terms.append(w)
    seen, out = set(), []
    for t in terms:
        t = t.lower()
        if t not in seen:
            seen.add(t); out.append(t)
    return out


def _fts_query(terms: list[str]) -> str:
    parts = []
    for t in terms:
        t = t.replace('"', "")
        parts.append(f'"{t}"')
    return " OR ".join(parts)


def search(con, q: str, coach_ids=None, k: int = 12, source_types=None, date_from=None, date_to=None, include_weak=False,
           exclude_items=None) -> dict:
    coach_ids = coach_ids or detect_coaches(q)
    terms = expand(q)
    if coach_ids and len([t for t in terms if t not in {m for c in coaches() for m in c.get("method_terms", [])}]) == 0:
        # "approach of X vs Y" with no topic word -> each coach's defining method vocabulary
        from .config import coach as _c
        terms = list(dict.fromkeys(terms + [t for cid in coach_ids for t in _c(cid).get("method_terms", [])]))
    res = {"terms": terms, "coaches": coach_ids, "passages": [], "metadata_hits": [], "weak_hits": []}
    if not terms:
        return res
    fq = _fts_query(terms)
    from .config import active_ids
    act = active_ids()
    filt, args = [f"i.coach IN ({','.join('?' * len(act))})"], list(act)
    if coach_ids:
        filt.append(f"i.coach IN ({','.join('?' * len(coach_ids))})"); args += coach_ids
    if source_types:
        filt.append(f"i.source_type IN ({','.join('?' * len(source_types))})"); args += source_types
    if exclude_items:  # e.g. books a cabinet table does not quote
        filt.append(f"i.id NOT IN ({','.join('?' * len(exclude_items))})"); args += list(exclude_items)
    if date_from:
        filt.append("i.published_at >= ?"); args.append(date_from)
    if date_to:
        filt.append("i.published_at <= ?"); args.append(date_to)
    where = (" AND " + " AND ".join(filt)) if filt else ""
    rows = con.execute(f"""
        SELECT c.*, i.coach, i.title, i.canonical_url, i.publisher, i.published_at, i.source_type, i.attribution,
               i.attribution_evidence, i.flags, i.promo, i.platform, bm25(chunks_fts) AS score
        FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.chunk_id JOIN items i ON i.id = c.item_id
        WHERE chunks_fts MATCH ? AND i.duplicate_of IS NULL {where}
        ORDER BY score LIMIT ?""", [fq, *args, k * 4]).fetchall()
    per_coach: dict[str, int] = {}
    for r in rows:
        d = dict(r)
        d["tags"] = json.loads(d["tags"] or "{}")
        d["flags"] = json.loads(d["flags"] or "[]")
        # number of distinct query terms present: favours passages that answer the whole question
        d["coverage"] = sum(1 for t in terms if t in d["text"].lower())
        if d["attribution"] in ("mentioned", "rejected"):
            res["weak_hits"].append(d)
            continue
        if per_coach.get(d["coach"], 0) >= max(3, k // max(1, len(coach_ids) or 2)):
            continue  # keep comparisons balanced
        per_coach[d["coach"]] = per_coach.get(d["coach"], 0) + 1
        res["passages"].append(d)
    res["passages"].sort(key=lambda d: (-d["coverage"], d["score"]))
    res["passages"] = res["passages"][:k]
    meta = con.execute(f"""
        SELECT i.*, bm25(items_fts) AS score FROM items_fts JOIN items i ON i.id = items_fts.item_id
        WHERE items_fts MATCH ? AND i.duplicate_of IS NULL {where} ORDER BY score LIMIT 40""", [fq, *args]).fetchall()
    have = {p["item_id"] for p in res["passages"]}
    for m in meta:
        d = dict(m)
        if d["id"] in have:
            continue
        (res["weak_hits"] if d["attribution"] in ("mentioned", "rejected") else res["metadata_hits"]).append(d)
    res["metadata_hits"] = res["metadata_hits"][:12]
    res["weak_hits"] = res["weak_hits"][:8]
    return res


def cite_url(item_or_passage: dict) -> str:
    url = item_or_passage.get("canonical_url") or ""
    m = re.match(r"עמ' (\d+)", item_or_passage.get("locator") or "")
    if m and item_or_passage.get("platform") == "library":
        return f"{url}#page={m.group(1)}"
    st = item_or_passage.get("start_sec")
    if st is not None and "youtube.com/watch" in url:
        return f"{url}&t={int(st)}s"
    return url


def fmt_time(sec) -> str:
    if sec is None:
        return ""
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"
