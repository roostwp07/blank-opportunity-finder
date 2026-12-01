"""Currency -> CAD, using Bank of Canada's Valet API (free, official)."""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger(__name__)

# Rough fallbacks so a Bank of Canada outage never stops a run. Only used for
# the approximate "fee under $X" filter, so precision doesn't matter.
FALLBACK = {"CAD": 1.0, "USD": 1.38, "EUR": 1.50, "GBP": 1.75}


class FX:
    def __init__(self, offline: bool = False):
        self.offline = offline
        self._cache: dict[str, float] = {"CAD": 1.0}

    def rate(self, currency: str) -> float | None:
        currency = currency.upper()
        if currency in self._cache:
            return self._cache[currency]
        rate = None
        if not self.offline:
            try:
                r = httpx.get(
                    f"https://www.bankofcanada.ca/valet/observations/FX{currency}CAD/json",
                    params={"recent": 1}, timeout=10)
                r.raise_for_status()
                rate = float(r.json()["observations"][0][f"FX{currency}CAD"]["v"])
            except Exception as e:  # noqa: BLE001 - any failure -> fallback
                log.warning("Bank of Canada rate for %s failed (%s); using fallback", currency, e)
        rate = rate or FALLBACK.get(currency)
        if rate:
            self._cache[currency] = rate
        return rate

    def to_cad(self, amount: float, currency: str) -> float | None:
        rate = self.rate(currency)
        return round(amount * rate, 2) if rate else None
