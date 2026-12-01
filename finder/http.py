"""Polite HTTP: robots.txt, per-domain rate limit, identifying user agent, disk cache.

Rules from the brief that live here:
  * never fetch a URL robots.txt disallows
  * rate-limit per domain
  * identify BLANK + a contact email in the user agent
  * never retry around a 401/403/429 (no bypassing bot protection)
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger(__name__)
BOT_NAME = "BLANKOpportunityBot"


class Blocked(Exception):
    """robots.txt (or the server) says we may not fetch this."""


class PoliteClient:
    def __init__(self, contact: str | None = None, delay: float = 3.0,
                 cache_dir: str = ".cache/http", cache_ttl: int = 6 * 3600,
                 timeout: float = 20.0):
        self.contact = contact or os.environ.get("BLANK_CONTACT_EMAIL")
        self.delay = delay
        self.cache_dir = Path(cache_dir)
        self.cache_ttl = cache_ttl
        self.timeout = timeout
        self._last_hit: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser] = {}
        self._http: httpx.Client | None = None

    # -- plumbing ---------------------------------------------------------
    @property
    def user_agent(self) -> str:
        if not self.contact:
            raise RuntimeError("Set BLANK_CONTACT_EMAIL (a BLANK-owned address) so "
                               "site owners can reach us. See .env.example.")
        return f"{BOT_NAME}/0.1 (+https://blankarts.org; contact: {self.contact})"

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(headers={"User-Agent": self.user_agent},
                                      timeout=self.timeout, follow_redirects=True)
        return self._http

    def _wait(self, host: str, extra: float | None = None) -> None:
        gap = max(self.delay, extra or 0)
        elapsed = time.monotonic() - self._last_hit.get(host, 0)
        if elapsed < gap:
            time.sleep(gap - elapsed)
        self._last_hit[host] = time.monotonic()

    def _robots_for(self, url: str) -> RobotFileParser:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base in self._robots:
            return self._robots[base]
        rp = RobotFileParser()
        try:
            self._wait(p.netloc)
            r = self._client().get(f"{base}/robots.txt")
        except httpx.HTTPError as e:
            raise Blocked(f"could not read robots.txt for {base}: {e}") from e
        if r.status_code in (401, 403):
            rp.disallow_all = True
        elif r.status_code >= 500:
            raise Blocked(f"robots.txt for {base} returned {r.status_code}")
        elif r.status_code >= 400:
            rp.allow_all = True  # no robots.txt = no rules
        else:
            rp.parse(r.text.splitlines())
        self._robots[base] = rp
        return rp

    # -- cache ------------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / (hashlib.sha1(url.encode()).hexdigest() + ".json")

    def _cache_read(self, url: str) -> str | None:
        f = self._cache_path(url)
        if not f.exists():
            return None
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            return None
        return data["text"] if time.time() - data["at"] < self.cache_ttl else None

    def _cache_write(self, url: str, text: str) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_path(url).write_text(json.dumps({"at": time.time(), "text": text}))

    # -- public -----------------------------------------------------------
    def get(self, url: str) -> str:
        if url.startswith("file://"):  # local fixtures for tests / demo
            return Path(url[len("file://"):]).read_text(encoding="utf-8")

        cached = self._cache_read(url)
        if cached is not None:
            return cached

        rp = self._robots_for(url)
        if not rp.can_fetch(BOT_NAME, url):
            raise Blocked(f"robots.txt disallows {url}")
        host = urlparse(url).netloc
        self._wait(host, rp.crawl_delay(BOT_NAME))

        last_err: Exception | None = None
        for attempt in range(3):
            try:
                r = self._client().get(url)
                if r.status_code >= 500:
                    raise httpx.HTTPStatusError("server error", request=r.request, response=r)
                r.raise_for_status()  # 401/403/429 etc: fail, never work around
                self._cache_write(url, r.text)
                return r.text
            except httpx.HTTPStatusError as e:
                if e.response.status_code < 500:
                    raise
                last_err = e
            except httpx.TransportError as e:
                last_err = e
            time.sleep(2 ** attempt)
        raise last_err  # type: ignore[misc]
