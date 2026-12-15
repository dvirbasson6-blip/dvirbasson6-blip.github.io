"""Discovery: build the catalog. Nothing here downloads full content. It records what exists and who made it."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime

from . import attribution as A
from .config import coach as get_coach, coaches, settings
from .db import get_checkpoint, log_source_check, now, set_checkpoint, upsert_item
from .net import AccessError, classify_exception, get

YTDLP = [sys.executable, "-m", "yt_dlp"]


def _ytdlp_json_lines(url: str, limit: int | None) -> list[dict]:
    cmd = [*YTDLP, "--flat-playlist", "--dump-json", "--no-warnings", "--ignore-errors"]
    if limit:
        cmd += ["-I", f"1:{limit}"]
    p = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=900)
    out = [json.loads(l) for l in p.stdout.splitlines() if l.strip().startswith("{")]
    if not out and p.returncode != 0:
        raise classify_exception(Exception(p.stderr[-800:]))
    return out


def _yt_date(e: dict) -> str | None:
    d = e.get("upload_date")
    if d and re.fullmatch(r"\d{8}", d):
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    ts = e.get("timestamp") or e.get("release_timestamp")
    if ts:
        return datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
    return None


def _add_youtube_entry(con, c: dict, e: dict, source_type: str, found_via: str, channel_hint: dict | None = None) -> bool:
    if channel_hint:  # channel-tab listings omit per-entry channel ids
        e.setdefault("channel_id", channel_hint.get("channel_id"))
        e.setdefault("channel", channel_hint.get("channel"))
    vid = e.get("id")
    if not vid:
        return False
    attr, ev, flags = A.classify_youtube(e, c)
    url = e.get("url") or f"https://www.youtube.com/watch?v={vid}"
    if source_type == "playlist":
        url = f"https://www.youtube.com/playlist?list={vid}"
    elif "/shorts/" in (e.get("url") or ""):
        source_type = "short"
    title = e.get("title") or ""
    if A.PROMO_HINTS.search(title + " " + (e.get("description") or "")):
        flags.append("promo")
    pub = _yt_date(e)
    if c.get("posthumous_after") and pub and pub > c["posthumous_after"]:
        flags.append("posthumous_upload")
    _, new = upsert_item(
        con, item_key=f"youtube:{vid}", coach=c["id"], title=title, description=e.get("description"),
        publisher=e.get("channel") or e.get("uploader"), publisher_id=e.get("channel_id"),
        canonical_url=url, platform="youtube", platform_id=vid, source_type=source_type,
        published_at=pub, duration_sec=int(e["duration"]) if e.get("duration") else None,
        attribution=attr, attribution_evidence=ev, flags=flags, promo=int("promo" in flags),
        access_status="unknown", process_status="pending" if source_type != "playlist" else "metadata_only",
        found_via=found_via, last_checked=now(),
    )
    return new


def youtube(con, cid: str, limit: int | None = None, queries: bool = True, tabs: list[str] | None = None) -> dict:
    c = get_coach(cid)
    stats = {"found": 0, "new": 0, "errors": []}
    tabs = tabs or settings()["discovery"]["youtube_tabs"]
    per_tab = limit or settings()["discovery"]["youtube_max_items_per_tab"] or None
    for ch in c.get("channels", []):
        if ch["platform"] != "youtube":
            continue
        for tab in tabs:
            src = f"youtube:{ch['handle']}/{tab}"
            try:
                entries = _ytdlp_json_lines(f"https://www.youtube.com/{ch['handle']}/{tab}", per_tab)
            except AccessError as e:
                log_source_check(con, cid, src, e.status, note=e.detail)
                stats["errors"].append(f"{src}: {e.status}")
                continue
            st = {"videos": "video", "shorts": "short", "streams": "stream", "playlists": "playlist"}[tab]
            hint = {"channel_id": ch["channel_id"], "channel": ch["handle"]}
            new = sum(_add_youtube_entry(con, c, e, st, src, hint) for e in entries)
            total = entries[0].get("playlist_count") if entries else None
            full = per_tab is None
            log_source_check(con, cid, src, "ok" if full else "partial", len(entries), new,
                             note="full pagination" if full else f"limited to first {per_tab} items (pilot)",
                             total_known=total, total_known_from="yt-dlp playlist_count" if total else None)
            stats["found"] += len(entries); stats["new"] += new
            con.commit()
    if queries:
        n = limit or settings()["discovery"]["youtube_search_results_per_query"]
        for q in c.get("youtube_queries", []):
            src = f"youtube-search:{q}"
            try:
                entries = _ytdlp_json_lines(f"ytsearch{n}:{q}", None)
            except AccessError as e:
                log_source_check(con, cid, src, e.status, note=e.detail)
                stats["errors"].append(f"{src}: {e.status}")
                continue
            new = sum(_add_youtube_entry(con, c, e, "video", src) for e in entries)
            log_source_check(con, cid, src, "partial", len(entries), new,
                             note=f"YouTube search returns a ranked sample (top {n}), not a complete list")
            stats["found"] += len(entries); stats["new"] += new
            con.commit()
    return stats


# ---------------------------------------------------------------- RSS / podcasts
def _rss_items(xml_text: str):
    root = ET.fromstring(xml_text)
    ns = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd", "dc": "http://purl.org/dc/elements/1.1/",
          "atom": "http://www.w3.org/2005/Atom"}
    for it in root.iter("item"):
        enc = it.find("enclosure")
        yield {
            "title": (it.findtext("title") or "").strip(),
            "link": (it.findtext("link") or "").strip() or (enc.get("url") if enc is not None else ""),
            "guid": (it.findtext("guid") or "").strip(),
            "date": it.findtext("pubDate"),
            "author": it.findtext("dc:creator", namespaces=ns) or it.findtext("itunes:author", namespaces=ns),
            "description": re.sub(r"<[^>]+>", " ", it.findtext("description") or "")[:2000],
            "audio": enc.get("url") if enc is not None else None,
            "duration": it.findtext("itunes:duration", namespaces=ns),
        }


def _parse_date(s):
    if not s:
        return None
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(s).strftime("%Y-%m-%d")
    except Exception:
        return s[:10]


def feeds(con, cid: str) -> dict:
    c = get_coach(cid)
    stats = {"found": 0, "new": 0, "errors": []}
    feed_list = list(c.get("feeds", []))
    for itid in c.get("itunes_ids", []):  # resolve podcast RSS via the public iTunes lookup API
        try:
            r = get(f"https://itunes.apple.com/lookup?id={itid}", check_robots=False).json()
            for res in r.get("results", []):
                if res.get("feedUrl") and all(f["url"] != res["feedUrl"] for f in feed_list):
                    feed_list.append({"url": res["feedUrl"], "kind": "podcast", "ownership": "brand_cohosted", "title": res.get("collectionName")})
        except AccessError as e:
            log_source_check(con, cid, f"itunes:{itid}", e.status, note=e.detail)
            stats["errors"].append(f"itunes:{itid}: {e.status}")
    for f in feed_list:
        src = f"rss:{f['url']}"
        try:
            items = list(_rss_items(get(f["url"], check_robots=False).text))
        except AccessError as e:
            log_source_check(con, cid, src, e.status, note=e.detail)
            stats["errors"].append(f"{src}: {e.status}")
            continue
        except ET.ParseError as e:
            log_source_check(con, cid, src, "failed", note=f"XML parse error {e}")
            continue
        new = 0
        for it in items:
            if f["ownership"] == "brand_multi_author":
                attr, ev = A.classify_byline(it["author"], it["title"] + " " + it["description"], c)
            elif f["ownership"] == "own":
                attr, ev = "primary_author", f"coach's own feed: {f.get('title') or f['url']}"
            else:
                attr, ev = "brand_channel", f"co-hosted podcast ({f.get('title')}). Identify the speaker"
            key = it["guid"] or it["link"]
            _, isnew = upsert_item(
                con, item_key=f"rss:{key}", coach=cid, title=it["title"], description=it["description"],
                publisher=f.get("title") or f["url"], canonical_url=it["link"] or it["audio"], platform="rss",
                platform_id=key, source_type="podcast" if f["kind"] == "podcast" else "article",
                published_at=_parse_date(it["date"]), attribution=attr, attribution_evidence=ev,
                flags=["multi_speaker"] if attr == "brand_channel" else [], found_via=src, last_checked=now(),
            )
            new += isnew
        log_source_check(con, cid, src, "ok", len(items), new,
                         note="RSS often shows only the latest N items. Older items come from the archive or sitemap")
        stats["found"] += len(items); stats["new"] += new
        con.commit()
    return stats


# ---------------------------------------------------------------- research
def research(con, cid: str, limit: int = 200) -> dict:
    c = get_coach(cid)
    ra = c.get("research_author")
    stats = {"found": 0, "new": 0, "errors": []}
    if not ra:
        log_source_check(con, cid, "research", "skipped", note="no research author configured for this coach")
        return stats
    try:
        base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        ids = get(f"{base}/esearch.fcgi", params={"db": "pubmed", "term": ra["pubmed"], "retmax": limit, "retmode": "json"},
                  check_robots=False).json()["esearchresult"]["idlist"]
        if ids:
            summ = get(f"{base}/esummary.fcgi", params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"}, check_robots=False).json()["result"]
            new = 0
            for pmid in ids:
                s = summ.get(pmid, {})
                doi = next((a["value"] for a in s.get("articleids", []) if a.get("idtype") == "doi"), None)
                authors = [a.get("name", "") for a in s.get("authors", [])]
                is_author = any(re.fullmatch(r"nuckols g\w*", a.lower()) for a in authors)
                _, isnew = upsert_item(
                    con, item_key=f"pubmed:{pmid}", coach=cid, title=s.get("title"), publisher=s.get("fulljournalname"),
                    canonical_url=f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    platform="pubmed", platform_id=pmid, source_type="study", published_at=(s.get("sortpubdate") or "")[:10].replace("/", "-"),
                    attribution="primary_author" if is_author else "unverified",
                    attribution_evidence=f"PubMed authors: {', '.join(authors[:8])}" + ("" if is_author else ". Author name not confirmed"),
                    description=f"DOI: {doi}" if doi else None, access_status="reference_only", process_status="metadata_only",
                    gap_reason="abstract or metadata only. Full text needs open access", found_via="pubmed", last_checked=now(),
                    flags=["coach_authored_research"] if is_author else ["name_collision_possible"],
                )
                new += isnew
            stats["found"] += len(ids); stats["new"] += new
        log_source_check(con, cid, "pubmed", "ok", len(ids), stats["new"], total_known=len(ids), total_known_from="PubMed esearch count")
    except AccessError as e:
        log_source_check(con, cid, "pubmed", e.status, note=e.detail)
        stats["errors"].append(f"pubmed: {e.status}")
    try:
        r = get("https://api.crossref.org/works", params={"query.author": ra["crossref_name"], "rows": 100}, check_robots=False).json()
        new = 0
        for w in r["message"]["items"]:
            names = [f"{a.get('given','')} {a.get('family','')}".strip() for a in w.get("author", [])]
            if not any(n.lower().startswith("greg") and "nuckols" in n.lower() for n in names):
                continue
            doi = w.get("DOI")
            y = (w.get("issued", {}).get("date-parts") or [[None]])[0][0]
            _, isnew = upsert_item(
                con, item_key=f"doi:{doi.lower()}", coach=cid, title=(w.get("title") or [""])[0],
                publisher=(w.get("container-title") or [""])[0], canonical_url=f"https://doi.org/{doi}", platform="crossref",
                platform_id=doi, source_type="study", published_at=str(y) if y else None, attribution="primary_author",
                attribution_evidence=f"Crossref authors: {', '.join(names[:8])}", access_status="reference_only",
                process_status="metadata_only", found_via="crossref", last_checked=now(), flags=["coach_authored_research"],
            )
            new += isnew
        log_source_check(con, cid, "crossref", "ok", len(r["message"]["items"]), new)
        stats["new"] += new
    except AccessError as e:
        log_source_check(con, cid, "crossref", e.status, note=e.detail)
        stats["errors"].append(f"crossref: {e.status}")
    con.commit()
    return stats


# ---------------------------------------------------------------- web seeds (author pages / sitemaps)
def web(con, cid: str, limit: int = 200) -> dict:
    """Read an author index page and list article links. Content is extracted later in processing."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlparse

    c = get_coach(cid)
    stats = {"found": 0, "new": 0, "errors": []}
    for seed in c.get("web_seeds", []):
        src = f"web:{seed}"
        try:
            html = get(seed).text
        except AccessError as e:
            log_source_check(con, cid, src, e.status, note=e.detail)
            stats["errors"].append(f"{src}: {e.status}")
            # still catalog the seed itself so the gap is visible
            upsert_item(con, item_key=f"url:{seed}", coach=cid, title=seed, canonical_url=seed, platform="web",
                        source_type="index_page", attribution="unverified", attribution_evidence="seed page from config",
                        found_via=src, last_checked=now(), gap_reason=e.detail)
            con.execute("UPDATE items SET access_status=? WHERE item_key=?", (e.status, f"{cid}|url:{seed}"))
            continue
        soup = BeautifulSoup(html, "html.parser")
        host = urlparse(seed).netloc
        links = []
        for a in soup.select("article a[href], h2 a[href], h3 a[href]"):
            href = urljoin(seed, a["href"])
            if urlparse(href).netloc == host and href not in links and len(a.get_text(strip=True)) > 15:
                links.append((href, a.get_text(" ", strip=True)))
        new = 0
        for href, title in links[:limit]:
            _, isnew = upsert_item(con, item_key=f"url:{href}", coach=cid, title=title, canonical_url=href, platform="web",
                                   publisher=host, source_type="article", attribution="unverified",
                                   attribution_evidence=f"listed on {seed}. Byline checked during processing", found_via=src, last_checked=now())
            new += isnew
        log_source_check(con, cid, src, "partial", len(links), new, note="first page of the index only. Pagination is generic and not guaranteed")
        stats["found"] += len(links); stats["new"] += new
        con.commit()
    return stats


SOURCES = {"youtube": youtube, "feeds": feeds, "research": research, "web": web}


def run(con, coach_ids=None, sources=None, limit=None) -> dict:
    out = {}
    for c in coaches():
        if (coach_ids and c["id"] not in coach_ids) or c.get("kind") == "library":
            continue
        for s in sources or SOURCES:
            fn = SOURCES[s]
            kw = {"limit": limit} if limit and s in ("youtube", "web", "research") else {}
            print(f"[discover] {c['id']} / {s} ...", flush=True)
            res = fn(con, c["id"], **kw)
            out[f"{c['id']}/{s}"] = res
            print(f"           found={res['found']} new={res['new']} errors={res['errors']}", flush=True)
        set_checkpoint(con, f"discover:{c['id']}", {"at": now(), "sources": sources or list(SOURCES)})
    con.commit()
    return out
