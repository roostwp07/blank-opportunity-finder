"""The one interface every source adapter implements."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Iterable

from ..http import PoliteClient
from ..models import RawListing


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


class Adapter(ABC):
    """An adapter turns one source into RawListings. Nothing else.
    Parsing, flagging, saving and error handling happen elsewhere, so adding a
    source never touches the rest of the system."""

    def __init__(self, cfg: dict, client: PoliteClient):
        self.cfg = cfg
        self.client = client

    @abstractmethod
    def fetch(self) -> Iterable[RawListing]: ...

    def keep(self, raw: RawListing) -> bool:
        """Optional keyword filter (for general news feeds)."""
        words = self.cfg.get("keywords")
        if not words:
            return True
        hay = f"{raw.title} {raw.text}".lower()
        return any(w.lower() in hay for w in words)
