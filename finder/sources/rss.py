"""RSS / Atom adapter. The preferred way in: feeds are meant to be read."""
from __future__ import annotations

from typing import Iterable

import feedparser
from bs4 import BeautifulSoup

from ..models import RawListing
from .base import Adapter, clean


class RssAdapter(Adapter):
    def fetch(self) -> Iterable[RawListing]:
        feed = feedparser.parse(self.client.get(self.cfg["url"]))
        if feed.bozo and not feed.entries:
            raise ValueError(f"feed did not parse: {feed.bozo_exception}")
        for e in feed.entries[: self.cfg.get("max_items", 100)]:
            body = e.get("summary", "")
            if e.get("content"):
                body += " " + " ".join(c.get("value", "") for c in e["content"])
            text = clean(BeautifulSoup(body, "html.parser").get_text(" "))
            raw = RawListing(title=clean(e.get("title", "")), url=e.get("link", ""), text=text)
            if raw.title and raw.url and self.keep(raw):
                yield raw
