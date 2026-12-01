"""RawListing -> Opportunity. Normalize, geocode, flag. No network except fx/geo."""
from __future__ import annotations

import re
from datetime import datetime

from . import normalize as n
from .fx import FX
from .geo import Geocoder
from .models import Opportunity, RawListing

HIGH_FEE_CAD = 50.0  # above this, a listing always goes to a human first


def build_opportunity(raw: RawListing, src: dict, now: datetime, fx: FX, geo: Geocoder) -> Opportunity:
    text = f"{raw.title}\n{raw.text}"
    org = src.get("organization")
    country = src.get("country")
    default_tz = src.get("default_tz", "America/Toronto")
    flags: list[str] = []

    # deadline
    dl = n.parse_deadline(text, default_tz, now.date())
    if dl is None:
        flags.append("no_deadline")  # missing/ambiguous: flag, never guess
    elif dl.time_assumed:
        flags.append("deadline_time_assumed")

    # fee
    fee = n.parse_fee(text, src.get("default_currency", "CAD"))
    cad = fx.to_cad(fee.amount, fee.currency) if fee.amount is not None else None
    if cad is not None and cad > HIGH_FEE_CAD:
        flags.append("high_fee")
    if n.flag_pay_to_show(text):
        flags.append("pay_to_show")

    # mediums / type / pay
    mediums, all_mediums = n.detect_mediums(text)
    pays, comp_note = n.detect_pay(text)
    otype = src.get("type") or n.detect_type(text)

    # location
    fmt = "online" if n.looks_online(text) else src.get("format", "in_person")
    city = None if fmt == "online" else src.get("city")
    lat = lng = None
    if city:
        hit = geo.lookup(city, src.get("region"), country)
        if hit:
            lat, lng = hit
        else:
            flags.append("not_geocoded")
    elif fmt == "in_person":
        flags.append("no_location")

    canadian = n.canadian_eligibility(text, country, src.get("open_to_canadian_default"))
    if canadian is False:
        flags.append("closed_to_canadians")

    stages = n.detect_stages(text)
    snippet = re.sub(r"\s+", " ", raw.text).strip()
    draft = (snippet[:200].rsplit(" ", 1)[0] + "..") if len(snippet) > 200 else snippet

    status = "published" if (src.get("trusted") and not flags) else "pending_review"

    return Opportunity(
        fingerprint=n.fingerprint(org, raw.title),
        title=raw.title.strip(), source_url=raw.url, source_name=src["name"],
        organization=org, type=otype, mediums=mediums, all_mediums=all_mediums,
        summary_draft=draft or None,
        city=city, region=src.get("region"), country=country, lat=lat, lng=lng, format=fmt,
        open_to_canadian_applicants=canadian,
        eligibility={"career_stage": stages} if stages else {},
        deadline=dl.utc if dl else None, deadline_original_tz=dl.tz if dl else None,
        fee_status=fee.status, entry_fee_amount=fee.amount, entry_fee_currency=fee.currency,
        entry_fee_cad=cad, fee_waiver=fee.waiver,
        pays_artist=True if (pays or otype == "grant") else None, compensation_note=comp_note,
        language=src.get("language", "en"), status=status, flags=flags, last_verified=now,
    )
