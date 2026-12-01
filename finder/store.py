"""Where results go: Supabase (real runs) or local JSON files (dry runs / demo)."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .models import Opportunity, SourceRun

log = logging.getLogger(__name__)


class LocalStore:
    """Writes out/listings.json and out/source_health.json. No account needed."""

    def __init__(self, out_dir: str = "out"):
        self.out = Path(out_dir)

    def save(self, opps: list[Opportunity], runs: list[SourceRun]) -> None:
        self.out.mkdir(exist_ok=True)
        (self.out / "listings.json").write_text(
            json.dumps([o.to_row() for o in opps], indent=2, ensure_ascii=False))
        (self.out / "source_health.json").write_text(
            json.dumps([r.__dict__ for r in runs], indent=2))
        log.info("wrote %d listings to %s/", len(opps), self.out)


class SupabaseStore:
    """Talks to Supabase's REST API (PostgREST) with plain httpx. No extra SDK.

    New listing      -> inserted as pending_review (or published if source is trusted + clean)
    Existing listing -> only deadline/last_verified are touched, so an admin's edits and
                        approvals are never overwritten by the scraper.
    A changed deadline is recorded (deadline_changed_at) so reminders get rescheduled.
    """

    def __init__(self, url: str, key: str):
        self.base = url.rstrip("/") + "/rest/v1"
        self.h = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):  # legacy JWT service_role key; new sb_secret_ keys go on apikey only
            self.h["Authorization"] = f"Bearer {key}"

    def _req(self, method: str, path: str, headers: dict | None = None, **kw) -> httpx.Response:
        r = httpx.request(method, self.base + path, headers=headers or self.h, timeout=30, **kw)
        r.raise_for_status()
        return r

    def save(self, opps: list[Opportunity], runs: list[SourceRun]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        existing: dict[str, dict] = {}
        fps = [o.fingerprint for o in opps]
        for i in range(0, len(fps), 100):
            chunk = ",".join(fps[i:i + 100])
            rows = self._req("GET", "/opportunities", params={
                "select": "fingerprint,deadline", "fingerprint": f"in.({chunk})"}).json()
            existing.update({r["fingerprint"]: r for r in rows})

        new = [o.to_row() for o in opps if o.fingerprint not in existing]
        if new:
            self._req("POST", "/opportunities", json=new, headers={**self.h, "Prefer": "return=minimal"})

        seen = []
        for o in opps:
            old = existing.get(o.fingerprint)
            if not old:
                continue
            seen.append(o.fingerprint)
            old_dl = datetime.fromisoformat(old["deadline"]) if old.get("deadline") else None
            if o.deadline and old_dl != o.deadline:
                self._req("PATCH", "/opportunities", params={"fingerprint": f"eq.{o.fingerprint}"},
                          json={"deadline": o.deadline.isoformat(), "deadline_original_tz": o.deadline_original_tz,
                                "deadline_changed_at": now})
        for i in range(0, len(seen), 100):
            self._req("PATCH", "/opportunities",
                      params={"fingerprint": f"in.({','.join(seen[i:i + 100])})"},
                      json={"last_verified": now})

        # anything whose deadline has passed stops being shown (and stops reminders)
        self._req("PATCH", "/opportunities",
                  params={"deadline": f"lt.{now}", "status": "in.(published,pending_review)"},
                  json={"status": "expired"})

        self._req("POST", "/source_health", json=[{**r.__dict__, "ran_at": now} for r in runs])
        log.info("supabase: %d new, %d already known", len(new), len(seen))


def get_store(dry_run: bool) -> LocalStore | SupabaseStore:
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
    if dry_run or not (url and key):
        if not dry_run:
            log.warning("SUPABASE_URL / SUPABASE_SERVICE_KEY not set: writing local JSON instead")
        return LocalStore()
    return SupabaseStore(url, key)
