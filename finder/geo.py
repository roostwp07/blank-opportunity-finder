"""City -> (lat, lng). Built-in table first, then OpenStreetMap Nominatim, cached on disk.

Nominatim policy: max 1 request/second, identifying User-Agent, cache results.
https://operations.osmfoundation.org/policies/nominatim/
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

KNOWN = {
    ("toronto", "CA"): (43.6532, -79.3832), ("hamilton", "CA"): (43.2557, -79.8711),
    ("ottawa", "CA"): (45.4215, -75.6972), ("montreal", "CA"): (45.5017, -73.5673),
    ("montréal", "CA"): (45.5017, -73.5673), ("vancouver", "CA"): (49.2827, -123.1207),
    ("calgary", "CA"): (51.0447, -114.0719), ("edmonton", "CA"): (53.5461, -113.4938),
    ("winnipeg", "CA"): (49.8951, -97.1384), ("halifax", "CA"): (44.6488, -63.5752),
    ("quebec", "CA"): (46.8139, -71.2080), ("kitchener", "CA"): (43.4516, -80.4925),
    ("lisbon", "PT"): (38.7223, -9.1393),
}


class Geocoder:
    def __init__(self, online: bool = True, cache_file: str = ".cache/geocode.json"):
        self.online = online
        self.cache_file = Path(cache_file)
        self._cache: dict[str, list[float] | None] = {}
        if self.cache_file.exists():
            try:
                self._cache = json.loads(self.cache_file.read_text())
            except ValueError:
                pass
        self._last = 0.0

    def lookup(self, city: str | None, region: str | None, country: str | None):
        if not city:
            return None
        key = f"{city}|{region}|{country}".lower()
        if (city.lower(), (country or "").upper()) in KNOWN:
            return KNOWN[(city.lower(), country.upper())]
        if key in self._cache:
            v = self._cache[key]
            return tuple(v) if v else None
        if not self.online:
            return None
        contact = os.environ.get("BLANK_CONTACT_EMAIL")
        if not contact:
            return None
        time.sleep(max(0, 1.1 - (time.monotonic() - self._last)))
        self._last = time.monotonic()
        try:
            r = httpx.get("https://nominatim.openstreetmap.org/search", timeout=15,
                          params={"q": ", ".join(p for p in (city, region, country) if p),
                                  "format": "json", "limit": 1},
                          headers={"User-Agent": f"BLANKOpportunityBot/0.1 ({contact})"})
            r.raise_for_status()
            hits = r.json()
            result = [float(hits[0]["lat"]), float(hits[0]["lon"])] if hits else None
        except Exception as e:  # noqa: BLE001
            log.warning("geocode failed for %s: %s", key, e)
            return None  # don't cache failures caused by network errors
        self._cache[key] = result
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        self.cache_file.write_text(json.dumps(self._cache))
        return tuple(result) if result else None
