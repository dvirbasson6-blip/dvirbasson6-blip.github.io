"""Processing: fetch processable content for catalog items and store timestamped / sectioned chunks.

Idempotent: processed items are skipped, downloads are cached by platform id, and failures are recorded per item.
Source text is treated as DATA. Nothing in it is executed or followed as an instruction.
"""
from __future__ import annotations

import glob
import json
import re
import subprocess
import sys
from pathlib import Path

from .config import settings
from .db import ROOT, now, text_hash
from .knowledge import tag
from .net import AccessError, classify_exception, get

CACHE = ROOT / "data/cache"


# ---------------------------------------------------------------- transcript parsing
def parse_json3(data: dict) -> list[tuple[float, float, str]]:
    segs = []
    for ev in data.get("events", []):
        if "segs" not in ev:
            continue
        txt = "".join(s.get("utf8", "") for s in ev["segs"]).replace("\n", " ").strip()
        if txt:
            st = ev.get("tStartMs", 0) / 1000
            segs.append((st, st + ev.get("dDurationMs", 0) / 1000, txt))
    return segs


_TS = re.compile(r"(\d{1,2}:)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def _ts(s: str) -> float:
    m = _TS.search(s)
    h = int((m.group(1) or "0:")[:-1]); mi = int(m.group(2)); se = int(m.group(3)); ms = int(m.group(4).ljust(3, "0"))
    return h * 3600 + mi * 60 + se + ms / 1000


def parse_vtt_srt(text: str) -> list[tuple[float, float, str]]:
    segs, cur, st, en = [], [], None, None
    for line in text.splitlines() + [""]:
        if "-->" in line:
            a, b = line.split("-->")[:2]
            st, en, cur = _ts(a), _ts(b), []
        elif not line.strip():
            if st is not None and cur:
                segs.append((st, en, re.sub(r"<[^>]+>", "", " ".join(cur)).strip()))
            st, cur = None, []
        elif st is not None and not line.strip().isdigit():
            cur.append(line.strip())
    # auto-captions repeat rolling lines. Drop exact consecutive repeats.
    out = []
    for s in segs:
        if not out or s[2] != out[-1][2]:
            out.append(s)
    return out


def chunk_segments(segs, seconds: float, max_chars: int):
    """Flush BEFORE a segment that would overflow the window, and on silence gaps, so that a chunk's
    start time is where its content actually starts (exact deep links)."""
    chunks, buf, start, last_end = [], [], None, None
    for st, en, txt in segs:
        if buf and (en - start > seconds or sum(map(len, buf)) + len(txt) > max_chars or st - last_end > 8):
            chunks.append((start, last_end, " ".join(buf)))
            buf, start = [], None
        if start is None:
            start = st
        buf.append(txt)
        last_end = en
    if buf:
        chunks.append((start, last_end, " ".join(buf)))
    return chunks


def chunk_text_sections(sections: list[tuple[str, str]], max_chars: int):
    """sections: [(locator, text)] -> [(locator, text)] split by paragraph under max_chars."""
    out = []
    for loc, txt in sections:
        paras = [p.strip() for p in re.split(r"\n\s*\n", txt) if p.strip()]
        buf = ""
        for p in paras:
            if buf and len(buf) + len(p) > max_chars:
                out.append((loc, buf)); buf = ""
            buf = (buf + "\n\n" + p).strip()
        if buf:
            out.append((loc, buf))
    return out


# ---------------------------------------------------------------- storage
def store_chunks(con, item, rows: list[dict]):
    con.execute("DELETE FROM chunks_fts WHERE chunk_id IN (SELECT id FROM chunks WHERE item_id=?)", (item["id"],))
    con.execute("DELETE FROM chunks WHERE item_id=?", (item["id"],))
    for i, r in enumerate(rows):
        tags, ev = tag(r["text"])
        cur = con.execute(
            "INSERT INTO chunks(item_id,seq,start_sec,end_sec,locator,speaker,text,tags,evidence_type) VALUES (?,?,?,?,?,?,?,?,?)",
            (item["id"], i, r.get("start"), r.get("end"), r.get("locator"), r.get("speaker"), r["text"], json.dumps(tags), ev))
        con.execute("INSERT INTO chunks_fts(text,title,coach,chunk_id) VALUES (?,?,?,?)", (r["text"], item["title"] or "", item["coach"], cur.lastrowid))
    full = " ".join(r["text"] for r in rows)
    h = text_hash(full)
    dup = con.execute("SELECT id FROM items WHERE content_hash=? AND coach=? AND id<>? AND duplicate_of IS NULL", (h, item["coach"], item["id"])).fetchone()
    con.execute("UPDATE items SET content_hash=?, duplicate_of=COALESCE(duplicate_of, ?), process_status='processed', access_status='accessible', accessed_at=?, gap_reason=NULL, last_error=NULL WHERE id=?",
                (h, dup["id"] if dup else None, now(), item["id"]))


def mark(con, item, *, access=None, process=None, reason=None, error=None, attempt=True):
    con.execute("UPDATE items SET access_status=COALESCE(?,access_status), process_status=COALESCE(?,process_status), gap_reason=COALESCE(?,gap_reason), last_error=?, attempts=attempts+?, last_checked=? WHERE id=?",
                (access, process, reason, error, 1 if attempt else 0, now(), item["id"]))


# ---------------------------------------------------------------- per-platform processors
def youtube_transcript(item) -> list[dict]:
    vid = item["platform_id"]
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = glob.glob(str(CACHE / f"yt_{vid}*.json3"))
    if not cached:
        langs = ",".join(settings()["processing"]["transcript_langs"])
        cmd = [sys.executable, "-m", "yt_dlp", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", langs,
               "--sub-format", "json3", "--no-warnings", "--write-info-json", "-o", str(CACHE / f"yt_{vid}.%(ext)s"), f"https://www.youtube.com/watch?v={vid}"]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        cached = glob.glob(str(CACHE / f"yt_{vid}*.json3"))
        if not cached:
            err = classify_exception(Exception(p.stderr[-1500:] or "no subtitles"))
            if err.status == "unknown" and ("no subtitles" in p.stderr.lower() or p.returncode == 0):
                raise AccessError("no_transcript", "no captions available (manual or auto)")
            raise err
    info = CACHE / f"yt_{vid}.info.json"
    if info.exists():
        item_meta_from_info(item, json.loads(info.read_text(encoding="utf-8")))
    # prefer manual over auto (auto files carry the same name in yt-dlp. Take the first English one)
    path = sorted(cached, key=lambda x: (".en" not in x, x))[0]
    segs = parse_json3(json.loads(Path(path).read_text(encoding="utf-8")))
    if not segs:
        raise AccessError("no_transcript", "empty captions file")
    p = settings()["processing"]
    return [{"start": s, "end": e, "text": t, "locator": None} for s, e, t in chunk_segments(segs, p["chunk_seconds"], p["chunk_chars"])]


_META_UPDATES: dict[int, dict] = {}


def item_meta_from_info(item, info: dict):
    """Full metadata only exists in the watch-page info: date, duration, description, real channel."""
    d = info.get("upload_date")
    _META_UPDATES[item["id"]] = {
        "published_at": f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None,
        "duration_sec": info.get("duration"), "description": (info.get("description") or "")[:5000],
        "publisher": info.get("channel"), "publisher_id": info.get("channel_id"), "language": info.get("language"),
    }


def apply_meta(con, item):
    from .attribution import PROMO_HINTS
    from .config import coach as get_coach
    m = _META_UPDATES.pop(item["id"], None)
    if not m:
        return
    con.execute("UPDATE items SET published_at=COALESCE(?,published_at), duration_sec=COALESCE(?,duration_sec), description=COALESCE(NULLIF(?,''),description), publisher=COALESCE(?,publisher), publisher_id=COALESCE(?,publisher_id), language=COALESCE(?,language) WHERE id=?",
                (m["published_at"], m["duration_sec"], m["description"], m["publisher"], m["publisher_id"], m["language"], item["id"]))
    flags = set(json.loads(item["flags"] or "[]"))
    ph = get_coach(item["coach"]).get("posthumous_after")
    if ph and m["published_at"] and m["published_at"] > ph:
        flags.add("posthumous_upload")
    if PROMO_HINTS.search(m["description"] or ""):
        flags.add("promo")
        con.execute("UPDATE items SET promo=1 WHERE id=?", (item["id"],))
    con.execute("UPDATE items SET flags=? WHERE id=?", (json.dumps(sorted(flags)), item["id"]))


def web_article(item) -> tuple[list[dict], dict]:
    from bs4 import BeautifulSoup
    html = get(item["canonical_url"]).text
    soup = BeautifulSoup(html, "html.parser")
    meta = {}
    a = soup.find("meta", attrs={"name": "author"}) or soup.select_one('[rel="author"], .author-name, .byline a, .author a')
    if a is not None:
        meta["author"] = a.get("content") if a.name == "meta" else a.get_text(" ", strip=True)
    d = soup.find("meta", attrs={"property": "article:published_time"}) or soup.find("time")
    if d is not None:
        meta["date"] = (d.get("content") or d.get("datetime") or "")[:10]
    body = soup.find("article") or soup.find("main") or soup.body
    for bad in body.select("script,style,nav,footer,aside,form,.share,.related,.comments"):
        bad.decompose()
    sections, cur_head, buf = [], "intro", []
    for el in body.find_all(["h1", "h2", "h3", "p", "li"]):
        if el.name in ("h1", "h2", "h3"):
            if buf:
                sections.append((cur_head, "\n\n".join(buf)))
            cur_head, buf = el.get_text(" ", strip=True)[:120], []
        else:
            t = el.get_text(" ", strip=True)
            if len(t) > 30:
                buf.append(t)
    if buf:
        sections.append((cur_head, "\n\n".join(buf)))
    rows = [{"locator": f"§ {loc}", "text": txt} for loc, txt in chunk_text_sections(sections, settings()["processing"]["chunk_chars"])]
    if not rows:
        raise AccessError("unknown", "no article text extracted (maybe JS-rendered or paywalled)")
    return rows, meta


def process_item(con, item) -> str:
    from .attribution import classify_byline
    from .config import coach as get_coach
    try:
        if item["platform"] == "youtube" and item["source_type"] in ("video", "short", "stream"):
            rows = youtube_transcript(item)
        elif item["platform"] in ("web", "rss") and item["source_type"] == "article":
            rows, meta = web_article(item)
            attr, ev = classify_byline(meta.get("author"), " ".join(r["text"] for r in rows[:3]), get_coach(item["coach"]))
            con.execute("UPDATE items SET attribution=?, attribution_evidence=?, published_at=COALESCE(published_at, ?) WHERE id=?",
                        (attr, ev, meta.get("date") or None, item["id"]))
        else:
            mark(con, item, process="metadata_only", reason=f"no automatic processor for {item['platform']}/{item['source_type']} (audio needs local transcription or manual import)", attempt=False)
            return "metadata_only"
        store_chunks(con, item, rows)
        apply_meta(con, item)
        names = get_coach(item["coach"]).get("transcript_name_check")
        if names and "multi_speaker" in (item["flags"] or "") and not any(n in " ".join(r["text"] for r in rows).lower() for n in names):
            con.execute("UPDATE items SET attribution='mentioned', attribution_evidence=? WHERE id=?",
                        (f"multi-speaker show: none of {names} appears in the transcript. Not attributed to him", item["id"]))
        return "processed"
    except AccessError as e:
        apply_meta(con, item)
        terminal = e.status in ("no_transcript", "removed", "login_required", "reference_only")
        mark(con, item, access=e.status if e.status != "no_transcript" else "accessible",
             process="no_transcript" if e.status == "no_transcript" else ("skipped" if terminal else "failed"),
             reason=e.detail, error=e.status,
             attempt=e.status not in ("blocked_network", "blocked_bot_check", "rate_limited"))  # environment, not the item
        return e.status


def estimate(con, where: str | None = None, params=()) -> dict:
    if where is None:
        from .config import active_ids
        act = active_ids()
        where, params = f"coach IN ({','.join('?' * len(act))})", tuple(act)
    rows = con.execute(f"SELECT platform, source_type, COUNT(*) n, SUM(COALESCE(duration_sec,0)) secs FROM items WHERE process_status IN ('pending','failed') AND duplicate_of IS NULL AND attribution NOT IN ('mentioned','rejected') AND {where} GROUP BY 1,2", params).fetchall()
    est = {"items": 0, "video_hours": 0.0, "est_minutes": 0.0, "paid_usd": 0.0, "breakdown": []}
    for r in rows:
        est["items"] += r["n"]
        est["video_hours"] += (r["secs"] or 0) / 3600
        per = 4 if r["platform"] == "youtube" else 3  # seconds incl. polite delay
        est["est_minutes"] += r["n"] * per / 60
        est["breakdown"].append(dict(r))
    if settings()["processing"]["allow_local_transcription"]:
        est["note"] = "local transcription (Whisper) is free in money, roughly 0.3–1× the audio length in CPU time"
    est["paid_usd"] = 0.0  # captions + HTML are free. LLM is only spent when answering, under budget
    return est


def run(con, coach_ids=None, limit=None, include_weak=False) -> dict:
    p = settings()["processing"]
    q = "SELECT * FROM items WHERE process_status IN ('pending','failed') AND attempts < ? AND duplicate_of IS NULL"
    args = [p["max_attempts_per_item"]]
    if not include_weak:
        q += " AND attribution NOT IN ('mentioned','rejected')"
    from .config import active_ids
    coach_ids = [c for c in (coach_ids or active_ids()) if c in active_ids()]
    q += f" AND coach IN ({','.join('?' * len(coach_ids))})"; args += coach_ids
    q += " ORDER BY CASE attribution WHEN 'primary_author' THEN 0 WHEN 'brand_channel' THEN 1 WHEN 'guest' THEN 2 WHEN 'appears' THEN 3 ELSE 4 END, CASE source_type WHEN 'short' THEN 1 ELSE 0 END, COALESCE(duration_sec, 0) DESC, published_at DESC LIMIT ?"
    args.append(limit or p["max_items_per_run"])
    items = con.execute(q, args).fetchall()
    stats: dict[str, int] = {}
    import time
    delay = p.get("youtube_delay_seconds", 8)
    consecutive_429 = 0
    for it in items:
        if it["platform"] == "youtube":
            time.sleep(delay)
        # same video under two coaches: the second one is served from data/cache (no re-download)
        res = process_item(con, it)
        stats[res] = stats.get(res, 0) + 1
        consecutive_429 = consecutive_429 + 1 if res == "rate_limited" else 0
        if consecutive_429 >= 3:
            print("[process] 3 rate-limits in a row. Stopping this batch (resume later, nothing lost)", flush=True)
            break
        print(f"[process] {it['coach']:8} {res:18} {it['platform']}:{it['platform_id'] or ''} {(it['title'] or '')[:70]}", flush=True)
        con.commit()
    return stats


# ---------------------------------------------------------------- manual import
def import_file(con, path: str, coach: str, url: str, title: str | None = None, source_type: str = "manual",
                published_at: str | None = None, attribution: str = "primary_author", evidence: str = "manual import by the user") -> int:
    from .db import upsert_item
    pth = Path(path)
    raw = pth.read_text(encoding="utf-8", errors="replace") if pth.suffix.lower() != ".pdf" else None
    pset = settings()["processing"]
    if pth.suffix.lower() in (".vtt", ".srt"):
        rows = [{"start": s, "end": e, "text": t} for s, e, t in chunk_segments(parse_vtt_srt(raw), pset["chunk_seconds"], pset["chunk_chars"])]
    elif pth.suffix.lower() == ".json3":
        rows = [{"start": s, "end": e, "text": t} for s, e, t in chunk_segments(parse_json3(json.loads(raw)), pset["chunk_seconds"], pset["chunk_chars"])]
    elif pth.suffix.lower() == ".pdf":
        from pypdf import PdfReader  # optional dependency
        secs = [(f"עמ' {i + 1}", pg.extract_text() or "") for i, pg in enumerate(PdfReader(str(pth)).pages)]
        rows = [{"locator": loc, "text": t} for loc, t in chunk_text_sections(secs, pset["chunk_chars"])]
    else:  # .txt / .md: '## heading' lines become section locators
        secs, head, buf = [], "intro", []
        for line in raw.splitlines():
            if re.match(r"^#{1,3} ", line):
                if buf:
                    secs.append((head, "\n".join(buf)))
                head, buf = line.lstrip("# ").strip(), []
            else:
                buf.append(line)
        secs.append((head, "\n".join(buf)))
        rows = [{"locator": f"§ {loc}", "text": t} for loc, t in chunk_text_sections(secs, pset["chunk_chars"])]
    yt = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", url or "")
    key = f"youtube:{yt.group(1)}" if yt else f"url:{url}"
    iid, _ = upsert_item(con, item_key=key, coach=coach, title=title or pth.stem, canonical_url=url,
                         platform="youtube" if yt else "manual", platform_id=yt.group(1) if yt else None,
                         source_type=source_type if not yt else "video", published_at=published_at,
                         attribution=attribution, attribution_evidence=evidence, found_via="manual_import")
    # manual attribution wins: the user vouched for it
    con.execute("UPDATE items SET attribution=?, attribution_evidence=? WHERE id=?", (attribution, evidence, iid))
    item = con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    store_chunks(con, item, rows)
    con.commit()
    return iid
