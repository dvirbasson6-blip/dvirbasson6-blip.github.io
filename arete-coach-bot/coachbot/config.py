from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


@lru_cache
def settings() -> dict:
    return json.loads((ROOT / "config/settings.json").read_text(encoding="utf-8"))


@lru_cache
def coaches() -> list[dict]:
    return json.loads((ROOT / "config/coaches.json").read_text(encoding="utf-8"))["coaches"]


def coach(cid: str) -> dict:
    for c in coaches():
        if c["id"] == cid:
            return c
    raise KeyError(f"unknown coach '{cid}'. Known: {[c['id'] for c in coaches()]}")


@lru_cache
def glossary() -> dict[str, list[str]]:
    return json.loads((ROOT / "config/glossary.json").read_text(encoding="utf-8"))["terms"]


def active_ids() -> list[str]:
    """Coaches currently in the cabinet. Items of removed coaches stay in the DB but are never served or processed."""
    return [c["id"] for c in coaches()]
