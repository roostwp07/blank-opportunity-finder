"""Data shapes shared by every part of the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawListing:
    """What an adapter hands to the pipeline: messy text, nothing parsed yet."""
    title: str
    url: str
    text: str = ""


@dataclass
class Opportunity:
    """One normalized listing. Field names match the `opportunities` table."""
    fingerprint: str
    title: str
    source_url: str
    source_name: str
    organization: str | None = None
    type: str = "other"
    mediums: list[str] = field(default_factory=list)
    all_mediums: bool = False
    summary: str | None = None          # written by a human in the review queue
    summary_draft: str | None = None    # short auto snippet to help the reviewer
    city: str | None = None
    region: str | None = None
    country: str | None = None
    lat: float | None = None
    lng: float | None = None
    format: str = "in_person"           # in_person | online
    open_to_canadian_applicants: bool | None = None
    eligibility: dict = field(default_factory=dict)
    deadline: datetime | None = None    # always UTC
    deadline_original_tz: str | None = None
    fee_status: str = "not_stated"      # free | paid | not_stated
    entry_fee_amount: float | None = None
    entry_fee_currency: str | None = None
    entry_fee_cad: float | None = None
    fee_waiver: bool | None = None
    pays_artist: bool | None = None
    compensation_note: str | None = None
    language: str = "en"
    status: str = "pending_review"      # pending_review | published | expired | rejected
    flags: list[str] = field(default_factory=list)
    last_verified: datetime | None = None

    def to_row(self) -> dict:
        row = {k: getattr(self, k) for k in self.__dataclass_fields__}
        for k in ("deadline", "last_verified"):
            row[k] = row[k].isoformat() if row[k] else None
        return row


@dataclass
class SourceRun:
    """Health record for one source in one run (feeds the source_health table)."""
    source_name: str
    ok: bool = True
    found: int = 0
    kept: int = 0
    expired: int = 0
    duplicates: int = 0
    errors: int = 0
    error: str | None = None
