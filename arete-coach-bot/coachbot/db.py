"""SQLite catalog + knowledge store. Single file, FTS5 for text search."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  item_key TEXT UNIQUE NOT NULL,          -- platform:platform_id  or  url:<sha1>
  coach TEXT NOT NULL,
  title TEXT,
  description TEXT,
  publisher TEXT,                          -- channel / site / journal
  publisher_id TEXT,
  canonical_url TEXT,
  platform TEXT,                           -- youtube, web, rss, pubmed, crossref, manual, instagram ...
  platform_id TEXT,
  source_type TEXT,                        -- video, short, stream, playlist, podcast, article, study, book, program, post
  published_at TEXT,                       -- ISO date or NULL
  discovered_at TEXT,
  accessed_at TEXT,
  language TEXT,
  duration_sec INTEGER,
  attribution TEXT,                        -- primary_author | brand_channel | appears | guest | secondary | mentioned | unverified | rejected
  attribution_evidence TEXT,
  access_status TEXT DEFAULT 'unknown',    -- accessible | blocked_network | blocked_bot_check | login_required | paywall | removed | reference_only | unknown
  process_status TEXT DEFAULT 'pending',   -- pending | processed | failed | no_transcript | metadata_only | skipped
  gap_reason TEXT,
  duplicate_of INTEGER,
  content_hash TEXT,
  title_norm TEXT,
  alt_urls TEXT DEFAULT '[]',
  promo INTEGER DEFAULT 0,                 -- sponsorship / product promotion detected
  flags TEXT DEFAULT '[]',                 -- e.g. posthumous_upload, multi_speaker
  found_via TEXT,                          -- which discovery source found it
  attempts INTEGER DEFAULT 0,
  last_error TEXT,
  last_checked TEXT
);
CREATE INDEX IF NOT EXISTS ix_items_coach ON items(coach);
CREATE INDEX IF NOT EXISTS ix_items_status ON items(process_status);
CREATE INDEX IF NOT EXISTS ix_items_titlenorm ON items(title_norm);

CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES items(id),
  seq INTEGER NOT NULL,
  start_sec REAL, end_sec REAL,
  locator TEXT,                            -- page / section / heading for text
  speaker TEXT,
  text TEXT NOT NULL,
  tags TEXT DEFAULT '{}',
  evidence_type TEXT,                      -- demonstration | personal_experience | recommendation | marketing | research | discussion
  UNIQUE(item_id, seq)
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  text, title, coach UNINDEXED, chunk_id UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
  title, description, coach UNINDEXED, item_id UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS checkpoints (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS source_checks (
  id INTEGER PRIMARY KEY, coach TEXT, source TEXT, checked_at TEXT,
  status TEXT, found INTEGER, new INTEGER, note TEXT, total_known INTEGER, total_known_from TEXT
);
CREATE TABLE IF NOT EXISTS llm_usage (id INTEGER PRIMARY KEY, at TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL);
"""


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def norm_title(t: str | None) -> str:
    t = (t or "").lower()
    t = re.sub(r"#\w+", " ", t)  # keep '| Part 2', '(Episode 59)' etc. They distinguish different items
    t = re.sub(r"[^\w֐-׿]+", " ", t)
    return " ".join(t.split())


def text_hash(text: str) -> str:
    return hashlib.sha1(" ".join(text.lower().split()).encode()).hexdigest()


def connect(path: str | None = None) -> sqlite3.Connection:
    if path is None:
        from .config import settings
        path = str(ROOT / settings()["db_path"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def upsert_item(con: sqlite3.Connection, **f) -> tuple[int, bool]:
    """Insert a catalog item or merge new info into an existing one. Returns (id, is_new).

    Never downgrades attribution or processing state that has already been established.
    """
    f.setdefault("discovered_at", now())
    # attribution is per coach, so the same video can be one row per coach. Downloads are cached by platform_id.
    if not f["item_key"].startswith(f["coach"] + "|"):
        f["item_key"] = f"{f['coach']}|{f['item_key']}"
    f["title_norm"] = norm_title(f.get("title"))
    row = con.execute("SELECT * FROM items WHERE item_key=?", (f["item_key"],)).fetchone()
    if row is None:
        # Same coach, same normalized title, different key -> likely re-upload/mirror. Keep but mark duplicate.
        if f["title_norm"] and len(f["title_norm"]) > 12:
            dup = con.execute(
                "SELECT id, canonical_url FROM items WHERE coach=? AND title_norm=? AND duplicate_of IS NULL AND item_key<>?",
                (f["coach"], f["title_norm"], f["item_key"]),
            ).fetchone()
            if dup:
                # title match alone is NOT proof (series parts, recurring Q&A titles). Flag only.
                # duplicate_of is set only by identical content (store_chunks content_hash).
                fl = f.get("flags") or []
                fl = json.loads(fl) if isinstance(fl, str) else list(fl)
                f["flags"] = fl + [f"possible_reupload_of:{dup['id']}"]
                alts = json.loads(con.execute("SELECT alt_urls FROM items WHERE id=?", (dup["id"],)).fetchone()[0] or "[]")
                if f.get("canonical_url") and f["canonical_url"] not in alts:
                    alts.append(f["canonical_url"])
                    con.execute("UPDATE items SET alt_urls=? WHERE id=?", (json.dumps(alts), dup["id"]))
        for k in ("flags", "alt_urls"):
            if isinstance(f.get(k), list):
                f[k] = json.dumps(f[k])
        cols = ",".join(f)
        con.execute(f"INSERT INTO items ({cols}) VALUES ({','.join('?' * len(f))})", list(f.values()))
        iid = con.execute("SELECT id FROM items WHERE item_key=?", (f["item_key"],)).fetchone()[0]
        con.execute("INSERT INTO items_fts(title, description, coach, item_id) VALUES (?,?,?,?)",
                    (f.get("title") or "", f.get("description") or "", f["coach"], iid))
        return iid, True

    # merge: fill blanks, upgrade attribution only to stronger levels
    strength = ["rejected", "mentioned", "unverified", "secondary", "appears", "guest", "brand_channel", "primary_author"]
    upd = {}
    for k, v in f.items():
        if k in ("item_key", "discovered_at") or v in (None, "", []):
            continue
        if k == "attribution":
            old = row["attribution"] or "unverified"
            if strength.index(v) > strength.index(old) if v in strength and old in strength else False:
                upd[k] = v
                upd["attribution_evidence"] = f.get("attribution_evidence")
            continue
        if k == "flags":
            merged = sorted(set(json.loads(row["flags"] or "[]")) | set(v if isinstance(v, list) else json.loads(v)))
            upd[k] = json.dumps(merged)
            continue
        if k in ("process_status", "access_status", "attribution_evidence"):
            continue  # managed by processing, not discovery
        if row[k] in (None, "") if k in row.keys() else False:
            upd[k] = v
    if "found_via" in f and f["found_via"] and f["found_via"] not in (row["found_via"] or ""):
        upd["found_via"] = ((row["found_via"] or "") + "," + f["found_via"]).strip(",")
    if upd:
        con.execute(f"UPDATE items SET {','.join(k + '=?' for k in upd)} WHERE id=?", [*upd.values(), row["id"]])
    return row["id"], False


def set_checkpoint(con, key, value):
    con.execute("INSERT INTO checkpoints(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, json.dumps(value), now()))


def get_checkpoint(con, key, default=None):
    r = con.execute("SELECT value FROM checkpoints WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def log_source_check(con, coach, source, status, found=0, new=0, note="", total_known=None, total_known_from=None):
    con.execute("INSERT INTO source_checks(coach,source,checked_at,status,found,new,note,total_known,total_known_from) VALUES (?,?,?,?,?,?,?,?,?)",
                (coach, source, now(), status, found, new, note, total_known, total_known_from))
