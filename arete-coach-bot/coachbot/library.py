"""Dvir's book library (config/library.json). Text stays in data/library/ (git-ignored). Each chunk keeps a
locator (page when the source has pages) and links to the book in Drive at that page."""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from .config import ROOT, settings

LIB = ROOT / "data/library"


def manifest() -> dict:
    return json.loads((ROOT / "config/library.json").read_text(encoding="utf-8"))


def drive_url(drive_id: str, page: int | None = None) -> str:
    return f"https://drive.google.com/file/d/{drive_id}/view" + (f"#page={page}" if page else "")


def _pages(book: dict) -> list[tuple[int | None, str]]:
    f = LIB / book["file"]
    if f.suffix == ".pdf":
        from pypdf import PdfReader
        return [(i + 1, p.extract_text() or "") for i, p in enumerate(PdfReader(str(f)).pages)]
    if f.suffix == ".epub":
        from bs4 import BeautifulSoup
        z = zipfile.ZipFile(f)
        txt = "\n\n".join(BeautifulSoup(z.read(n), "html.parser").get_text("\n") for n in sorted(z.namelist()) if n.endswith((".html", ".xhtml", ".htm")))
        return _approx(txt)
    txt = f.read_text(encoding="utf-8")
    txt = re.sub(r"(\[\\#\d+\]\(#\d+\)\s*)+", " ", txt)  # strip anchor lists left by the text extractor
    if book.get("page_marker"):
        parts = re.split(book["page_marker"], txt)
        # re.split with one group: [text_before_p1_marker, '1', text_after, '2', ...] ; the marker ENDS page N
        out, prev = [], parts[0]
        for i in range(1, len(parts) - 1, 2):
            out.append((int(parts[i]), prev)); prev = parts[i + 1]
        if prev.strip():
            out.append((None, prev))
        return out
    return _approx(txt)


def _approx(txt: str, size: int = 3500) -> list[tuple[None, str]]:
    return [(None, txt[i:i + size]) for i in range(0, len(txt), size)]


CH_RX = re.compile(r"^\s*(?:CHAPTER|Chapter|C H A P T E R)\s+([0-9]{1,2}|[A-Za-z]+)\s*[|:–—.-]?\s*(.{0,60})$", re.M)
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def _num(tok: str) -> int | None:
    return int(tok) if tok.isdigit() else WORDS.get(tok.lower())


def heading_rx(book: dict) -> tuple[re.Pattern, str]:
    """A book may set its own heading pattern (group 1: number, group 2: title) and Hebrew label,
    e.g. the UFC PI report's 'SECTION 12:' headings, cited as 'סעיף 12'. Default: chapters."""
    if book.get("chapter_regex"):
        return re.compile(book["chapter_regex"], re.M), book.get("chapter_label", "פרק")
    return CH_RX, "פרק"


def chapter_in(text: str, current: int = 0, rx: re.Pattern = CH_RX, label: str = "פרק") -> tuple[int, str] | None:
    """A real chapter heading on this page/section, or None. Never guessed:
    - a table-of-contents page (many lines ending in page numbers, or 3+ chapter lines) is ignored;
    - the title must start with a capital letter (not a sentence like 'Chapter 6, which ...');
    - chapters only move forward (a back-reference to an earlier chapter is ignored).
    With a book's own heading pattern (e.g. numbered SECTION headings on divider pages, often OCR'd), an unreadable
    title is dropped and the number kept, and a one- or two-line divider page is not taken for a contents page."""
    custom = rx is not CH_RX
    lines = [l for l in text.splitlines() if l.strip()]
    if lines and (len(lines) >= 3 or not custom) and sum(bool(re.search(r"\s\d{1,3}\s*$", l)) for l in lines) / len(lines) > 0.4:
        return None
    hits = rx.findall(text)
    if not hits or len(hits) >= 3:
        return None
    for tok, title in hits:
        n = _num(tok)
        title = re.sub(r"\s+\d+\s*$", "", title).strip(" |–-:")
        if n is None or n < current or n > current + 3:
            continue
        if title and not re.match(r"[A-Z0-9“\"]", title):
            if not custom:
                continue
            title = ""
        if custom and not re.match(r"[A-Z][A-Z&,:' -]{2,}", title):
            title = ""  # OCR noise such as 'bs' or '\\' is not a section title
        return n, f"{label} {tok}" + (f": {title}" if title else "")
    return None


def toc_titles(book: dict, pages) -> dict[int, str]:
    """Section titles read from the book's own contents pages (book key 'toc_regex': group 1 number, group 2 title).
    Read at import time from the local copy, so no book text goes into the repo. First listing of a number wins."""
    if not book.get("toc_regex"):
        return {}
    rx, out = re.compile(book["toc_regex"], re.M), {}
    for _, text in pages:
        for n, title in rx.findall(text):
            out.setdefault(int(n), title.strip(" :"))
    return out


def import_book(con, book: dict) -> int:
    from .db import upsert_item
    from .process import chunk_text_sections, store_chunks
    pages = _pages(book)
    pset = settings()["processing"]
    rows, n_sec, chapter, ch_no = [], 0, None, 0
    rx, label = heading_rx(book)
    toc = toc_titles(book, pages)
    for pg, text in pages:
        hit = chapter_in(text, ch_no, rx, label)
        if hit:
            ch_no, chapter = hit
            if toc.get(ch_no):
                chapter = f"{label} {ch_no}: {toc[ch_no]}"
        if len(text.strip()) < 40:
            continue
        n_sec += 1
        where = f"עמ' {pg}" if pg else f"קטע {n_sec} (מיקום משוער)"
        loc = f"{where} · {chapter}" if chapter else where
        for _, t in chunk_text_sections([(loc, text)], pset["chunk_chars"]):
            rows.append({"locator": loc, "text": t, "page": pg})
    coach = book.get("coach") or "library"
    attribution = "primary_author" if coach != "library" else "library_book"
    # Drive books link to Drive; a book from a public page (no drive_id) links to its public PDF.
    url = drive_url(book["drive_id"]) if book.get("drive_id") else book["pdf_url"]
    iid, _ = upsert_item(con, item_key=f"library:{book['id']}", coach=coach, title=book["title"],
                         canonical_url=url, platform="library", platform_id=book.get("drive_id") or book["id"],
                         source_type="book", published_at=book.get("year") or None, publisher=book.get("author") or None,
                         attribution=attribution, attribution_evidence=f"{'book in Dvir' + chr(39) + 's Drive library' if book.get('drive_id') else 'free PDF from ' + book.get('url', '')}; author: {book.get('author') or 'unknown'}. Coverage: {book.get('coverage')}",
                         found_via="library_import")
    con.execute("UPDATE items SET attribution=? WHERE id=?", (attribution, iid))
    item = con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    store_chunks(con, item, [{"locator": r["locator"], "text": r["text"]} for r in rows])
    con.execute("UPDATE items SET gap_reason=? WHERE id=?", (f"coverage: {book.get('coverage')}", iid))
    con.commit()
    return len(rows)


def purge_removed(con) -> int:
    """Drop index rows of books Dvir removed from the library (Drive files are untouched)."""
    n = 0
    for b in manifest().get("removed", []):
        for (iid,) in con.execute("SELECT id FROM items WHERE platform='library' AND platform_id=?", (b.get("drive_id") or b["id"],)).fetchall():
            ids = [r[0] for r in con.execute("SELECT id FROM chunks WHERE item_id=?", (iid,))]
            con.executemany("DELETE FROM chunks_fts WHERE chunk_id=?", [(i,) for i in ids])
            con.execute("DELETE FROM chunks WHERE item_id=?", (iid,))
            con.execute("DELETE FROM items_fts WHERE item_id=?", (iid,))
            con.execute("DELETE FROM items WHERE id=?", (iid,))
            n += 1
    con.commit()
    return n


def import_all(con) -> dict:
    out = {"_purged_removed_books": purge_removed(con)}
    for b in manifest()["books"]:
        if not (LIB / b["file"]).exists():
            out[b["id"]] = "missing file (download it from Drive into data/library/)"
            continue
        out[b["id"]] = import_book(con, b)
    return out
