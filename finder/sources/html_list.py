"""Config-driven HTML adapter: a list page, CSS selectors, optional detail pages.

Most gallery/arts-council sites need no code at all, just selectors in
config/sources.yaml. Use a custom adapter (see README) for anything stranger.
"""
from __future__ import annotations

import logging
from typing import Iterable
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http import Blocked
from ..models import RawListing
from .base import Adapter, clean

log = logging.getLogger(__name__)


class HtmlListAdapter(Adapter):
    def fetch(self) -> Iterable[RawListing]:
        cfg = self.cfg
        soup = BeautifulSoup(self.client.get(cfg["url"]), "html.parser")
        items = soup.select(cfg["item_selector"])[: cfg.get("max_items", 100)]
        for item in items:
            title_el = item.select_one(cfg.get("title_selector", "h2, h3, a"))
            link_el = item.select_one(cfg.get("link_selector", "a[href]"))
            if title_el is None or link_el is None:
                continue
            url = urljoin(cfg["url"], link_el.get("href", ""))
            text_el = item.select_one(cfg["text_selector"]) if cfg.get("text_selector") else item
            raw = RawListing(title=clean(title_el.get_text(" ")), url=url,
                             text=clean(text_el.get_text(" ")))
            if cfg.get("detail"):
                raw.text = self._detail(url) or raw.text
            if raw.title and raw.url and self.keep(raw):
                yield raw

    def _detail(self, url: str) -> str | None:
        """Fetch the listing's own page (deadline/fee often live there)."""
        try:
            soup = BeautifulSoup(self.client.get(url), "html.parser")
        except Exception as e:  # noqa: BLE001 - one bad detail page must not kill the source
            log.warning("detail page failed %s: %s (%s)", url, e, "robots" if isinstance(e, Blocked) else "error")
            return None
        for junk in soup(["script", "style", "nav", "footer", "header"]):
            junk.decompose()
        el = soup.select_one(self.cfg.get("detail_text_selector", "main, article, body"))
        return clean(el.get_text(" "))[:6000] if el else None
