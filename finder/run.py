"""Entry point:  python -m finder.run [--demo] [--dry-run] [--only NAME] [--config PATH]

Exit codes: 0 = all sources healthy, 2 = at least one source failed or returned
zero listings. GitHub Actions turns a non-zero exit into a failure email, which
is how BLANK finds out a source broke (target: within 24 hours).
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone

import yaml
from dotenv import load_dotenv

from .fx import FX
from .geo import Geocoder
from .http import PoliteClient
from .models import Opportunity, SourceRun
from .pipeline import build_opportunity
from .sources import ADAPTERS
from .store import get_store

log = logging.getLogger("finder")


def run(config_path: str, only: str | None = None, dry_run: bool = False, offline: bool = False) -> int:
    cfg = yaml.safe_load(open(config_path, encoding="utf-8"))
    defaults = cfg.get("defaults", {})
    client = PoliteClient(delay=defaults.get("delay_seconds", 3.0))
    fx, geo = FX(offline=offline), Geocoder(online=not offline)
    now = datetime.now(timezone.utc)

    kept: dict[str, Opportunity] = {}  # fingerprint -> listing (first source wins)
    runs: list[SourceRun] = []

    for src in cfg["sources"]:
        if not src.get("enabled", False) or (only and src["name"] != only):
            continue
        health = SourceRun(source_name=src["name"])
        runs.append(health)
        try:  # one broken source must never stop the others
            adapter = ADAPTERS[src["kind"]](src, client)
            for raw in adapter.fetch():
                health.found += 1
                try:
                    opp = build_opportunity(raw, src, now, fx, geo)
                except Exception as e:  # noqa: BLE001
                    health.errors += 1
                    log.warning("[%s] skipped %r: %s", src["name"], raw.title, e)
                    continue
                if opp.deadline and opp.deadline < now:
                    health.expired += 1
                elif opp.fingerprint in kept:
                    health.duplicates += 1
                else:
                    kept[opp.fingerprint] = opp
                    health.kept += 1
            if health.found == 0:
                raise RuntimeError("source returned zero listings (site changed or selectors broke?)")
        except Exception as e:  # noqa: BLE001
            health.ok, health.error = False, f"{type(e).__name__}: {e}"
            log.error("[%s] FAILED: %s", src["name"], health.error)

    opps = list(kept.values())
    get_store(dry_run).save(opps, runs)

    print(f"\n{'source':<22}{'ok':<5}{'found':>6}{'kept':>6}{'expired':>8}{'dupes':>6}{'errors':>7}")
    for r in runs:
        print(f"{r.source_name:<22}{'yes' if r.ok else 'NO':<5}{r.found:>6}{r.kept:>6}"
              f"{r.expired:>8}{r.duplicates:>6}{r.errors:>7}" + (f"  <- {r.error}" if r.error else ""))
    review = sum(1 for o in opps if o.status == "pending_review")
    print(f"\n{len(opps)} listings ({review} need review, {len(opps) - review} auto-published)")
    return 0 if all(r.ok for r in runs) else 2


def main() -> None:
    load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/sources.yaml")
    ap.add_argument("--only", help="run a single source by name")
    ap.add_argument("--dry-run", action="store_true", help="write local JSON, never touch Supabase")
    ap.add_argument("--demo", action="store_true", help="run offline against bundled sample pages")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if a.demo:
        sys.exit(run("config/sources.demo.yaml", a.only, dry_run=True, offline=True))
    sys.exit(run(a.config, a.only, a.dry_run))


if __name__ == "__main__":
    main()
