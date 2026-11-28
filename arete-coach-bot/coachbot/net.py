"""HTTP access with polite delay, robots.txt respect and error classification.

Error classes match the catalog's access_status values so blocked sources are recorded, not hidden.
"""
from __future__ import annotations

import time
import urllib.robotparser
from functools import lru_cache
from urllib.parse import urlparse

import requests

from .config import settings

_last: dict[str, float] = {}


class AccessError(Exception):
    def __init__(self, status: str, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def classify_exception(e: Exception) -> AccessError:
    s = str(e)
    if "403 Forbidden (agent proxy" in s or "Tunnel connection failed" in s or "NameResolution" in s or "getaddrinfo" in s:
        return AccessError("blocked_network", "host not reachable from this environment (network policy / DNS)")
    if "Sign in to confirm" in s or "/sorry/" in s or "not a bot" in s:
        return AccessError("blocked_bot_check", "YouTube bot check (common from cloud/datacenter IPs)")
    if "429" in s or "Too Many Requests" in s:
        return AccessError("rate_limited", "HTTP 429 from YouTube. Retry later at a slower pace")
    if "Private video" in s or "members-only" in s.lower() or "login" in s.lower():
        return AccessError("login_required", s[:200])
    if "Video unavailable" in s or "has been removed" in s or "404" in s:
        return AccessError("removed", s[:200])
    return AccessError("unknown", s[:300])


@lru_cache(maxsize=256)
def _robots(base: str):
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = requests.get(base + "/robots.txt", timeout=15, headers={"User-Agent": settings()["user_agent"]})
        if r.status_code >= 400:
            return None
        rp.parse(r.text.splitlines())
        return rp
    except Exception:
        return None


def get(url: str, *, check_robots: bool = True, timeout: int = 30, **kw) -> requests.Response:
    u = urlparse(url)
    host = u.netloc
    delay = settings()["request_delay_seconds"]
    wait = _last.get(host, 0) + delay - time.time()
    if wait > 0:
        time.sleep(wait)
    try:
        if check_robots:
            rp = _robots(f"{u.scheme}://{host}")
            if rp is not None and not rp.can_fetch(settings()["user_agent"], url):
                raise AccessError("reference_only", "disallowed by robots.txt: keep only metadata and link")
        r = requests.get(url, timeout=timeout, headers={"User-Agent": settings()["user_agent"]}, **kw)
    except AccessError:
        raise
    except Exception as e:  # network-level
        raise classify_exception(e) from e
    finally:
        _last[host] = time.time()
    if r.status_code in (401, 402):
        raise AccessError("login_required", f"HTTP {r.status_code}")
    if r.status_code == 403:
        raise AccessError("blocked_network" if "agent proxy" in r.text else "login_required", f"HTTP 403 {url}")
    if r.status_code in (404, 410):
        raise AccessError("removed", f"HTTP {r.status_code}")
    if r.status_code == 429:
        raise AccessError("rate_limited", "HTTP 429. Try again later")
    r.raise_for_status()
    return r
