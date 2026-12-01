# BLANK Opportunity Finder

Scrapes art opportunities (calls, grants, residencies, jobs), normalizes and flags
them, and stores them in Supabase for the BLANK Arts Society site. Runs daily on
GitHub Actions.

```
sources.yaml ─► adapters (rss | html) ─► pipeline (parse, geocode, flag) ─► Supabase ─► Wix
```

Each run fetches listings politely (robots.txt, rate limit, cache), parses deadlines
(UTC) and fees (CAD), flags anything risky or uncertain for human review, and marks
past-deadline rows `expired` so the site stops showing them. Dedupe is by org + title,
so extended deadlines update in place instead of duplicating. Admin edits are never
overwritten.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                          # offline tests
python -m finder.run --demo     # offline sample run -> out/listings.json
```

Real runs write to Supabase: run `supabase/schema.sql` in the Supabase SQL editor,
`cp .env.example .env` and fill it in, then `python -m finder.run`. `--dry-run` writes
local JSON instead of touching Supabase.

## Scheduled

`.github/workflows/scrape.yml` runs daily at 11:00 UTC. Set repo secrets
`SUPABASE_URL`, `SUPABASE_SERVICE_KEY` (the `sb_secret_...` key), and
`BLANK_CONTACT_EMAIL`. A broken or empty source makes the run fail and GitHub emails you.

## Add a source

Copy a template block in `config/sources.yaml`, fill in the selectors, set
`enabled: true`. Odd sites: add an `Adapter` subclass in `finder/sources/` and register
it in `finder/sources/__init__.py`.
