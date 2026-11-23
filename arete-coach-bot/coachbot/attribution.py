"""Who said it? Attribution rules shared by all discovery sources.

Levels (strongest first):
  primary_author  - the coach's own channel/feed/byline, verified in config
  brand_channel   - a brand/co-hosted channel tied to the coach; the speaker must be confirmed per item
  guest           - another publisher, and the title names the coach as guest/interviewee
  appears         - another publisher, and the title names the coach (likely features him, not confirmed)
  secondary       - a third party explaining or reviewing the coach's method
  mentioned       - the coach is only mentioned or the match is weak. Never treated as his statement
  rejected        - a known false identity (e.g. a look-alike channel)
"""
from __future__ import annotations

import re

SECONDARY_HINTS = re.compile(r"\b(review|reacts?|reaction|summary|explained by|my favorite|i tried|tried|tribute|breakdown|analysis of|routine|program|weeks? \d|week \d|revel\w+|segredo|protocolo?)\b", re.I)
GUEST_HINTS = re.compile(r"\b(ft\.?|feat\.?|with|interview|podcast|ep\.?|episode|guest|talks|q&a|seminar)\b", re.I)
PROMO_HINTS = re.compile(r"\b(use code|promo code|discount|sponsored|#ad\b|affiliate|% off|evogen|supplement stack|my supplements)\b", re.I)


def name_in(text: str, coach: dict) -> bool:
    t = (text or "").lower()
    strong = [a for a in coach["aliases"] if " " in a or len(a) > 6]  # avoid bare 'coan'/'sbs' false hits
    return any(a in t for a in strong)


def classify_youtube(entry: dict, coach: dict) -> tuple[str, str, list[str]]:
    ch_id = entry.get("channel_id") or ""
    title = entry.get("title") or ""
    flags: list[str] = []
    for rej in coach.get("rejected_identities", []):
        if rej.get("channel_id") == ch_id:
            return "rejected", f"rejected identity: {rej['reason']}", flags
    for pat in coach.get("exclude_title_patterns", []):
        if pat in title.lower():
            return "mentioned", f"title matches exclusion '{pat}' (e.g. a different person with the same surname)", flags
    for ch in coach.get("channels", []):
        if ch.get("channel_id") == ch_id:
            own = ch["ownership"]
            if own == "own":
                return "primary_author", f"coach's own verified channel {ch['handle']}", flags
            if own == "host_show":
                loose = coach.get("channel_title_filter", [])
                if name_in(title, coach) or any(w in title.lower() for w in loose):
                    flags.append("multi_speaker")
                    return "brand_channel", f"show he co-hosts ({ch['handle']}); his name in the title. Identify the speaker", flags
                return "mentioned", f"show channel {ch['handle']} without his name in the title. Not attributed to him", flags
            if own == "brand_affiliated" and not name_in(title, coach):
                return "mentioned", f"brand channel {ch['handle']} without his name in the title. Probably not him", flags
            # own_or_brand / brand_cohosted / brand_affiliated with the name in the title
            flags.append("speaker_unverified")
            return "brand_channel", f"brand channel {ch['handle']} ({own}). Confirm the speaker", flags
    if name_in(title, coach):
        if SECONDARY_HINTS.search(title):
            return "secondary", f"third party ({entry.get('channel')}) explaining or reviewing the coach's method", flags
        if GUEST_HINTS.search(title):
            return "guest", f"appearance on {entry.get('channel')}: name and an interview/guest marker in the title", flags
        return "appears", f"name in the title on {entry.get('channel')}. Presence not confirmed", flags
    return "mentioned", f"search result without his name in the title ({entry.get('channel')})", flags


def classify_byline(author: str | None, text_sample: str, coach: dict) -> tuple[str, str]:
    if author and name_in(author, coach):
        return "primary_author", f"byline: {author}"
    if author:
        return ("secondary" if name_in(text_sample, coach) else "mentioned"), f"byline: {author} (not the coach)"
    return "unverified", "no identifiable byline"
