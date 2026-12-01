-- Run once in the Supabase SQL editor (BLANK's dev project first).
create extension if not exists postgis;
-- create extension if not exists vector;  -- stretch goal #2 (bio matching)

create table if not exists opportunities (
  id                          uuid primary key default gen_random_uuid(),
  fingerprint                 text unique not null,           -- de-dup key (org + title)
  title                       text not null,
  organization                text,
  type                        text not null default 'other',
  mediums                     text[] not null default '{}',
  all_mediums                 boolean not null default false,
  summary                     text,                           -- human-written in review
  summary_draft               text,                           -- short auto snippet for the reviewer
  source_url                  text not null,
  source_name                 text not null,
  city                        text,
  region                      text,
  country                     text,
  lat                         double precision,
  lng                         double precision,
  geog                        geography(Point, 4326),         -- filled by trigger below
  format                      text not null default 'in_person',
  open_to_canadian_applicants boolean,
  eligibility                 jsonb not null default '{}',
  deadline                    timestamptz,                    -- UTC
  deadline_original_tz        text,                           -- IANA zone, e.g. Europe/Paris
  deadline_changed_at         timestamptz,                    -- set when a source extends a deadline
  fee_status                  text not null default 'not_stated',  -- free | paid | not_stated
  entry_fee_amount            numeric,
  entry_fee_currency          text,
  entry_fee_cad               numeric,
  fee_waiver                  boolean,                        -- null = unknown
  pays_artist                 boolean,                        -- null = unknown
  compensation_note           text,
  language                    text not null default 'en',
  status                      text not null default 'pending_review',
  flags                       text[] not null default '{}',
  featured                    boolean not null default false, -- "BLANK pick"
  first_seen                  timestamptz not null default now(),
  last_verified               timestamptz not null default now()
);

create index if not exists opp_status_deadline on opportunities (status, deadline);
create index if not exists opp_mediums on opportunities using gin (mediums);
create index if not exists opp_geog on opportunities using gist (geog);

create or replace function set_geog() returns trigger language plpgsql as $$
begin
  if new.lat is not null and new.lng is not null then
    new.geog := st_setsrid(st_makepoint(new.lng, new.lat), 4326)::geography;
  else
    new.geog := null;
  end if;
  return new;
end $$;

drop trigger if exists opp_set_geog on opportunities;
create trigger opp_set_geog before insert or update of lat, lng on opportunities
  for each row execute function set_geog();

create table if not exists source_health (
  id           bigint generated always as identity primary key,
  source_name  text not null,
  ran_at       timestamptz not null default now(),
  ok           boolean not null,
  found        int not null default 0,
  kept         int not null default 0,
  expired      int not null default 0,
  duplicates   int not null default 0,
  errors       int not null default 0,
  error        text
);

-- Scraper uses the service key (bypasses RLS). Nothing is readable by the public
-- until you add explicit policies for the member-facing app.
alter table opportunities enable row level security;
alter table source_health enable row level security;

-- Newer Supabase projects don't auto-grant tables created in SQL to the API roles.
grant select, insert, update on opportunities, source_health to service_role;
grant select on opportunities to anon;   -- Wix reads via the publishable key; RLS policies decide which rows

-- Example radius query (what the search page will run): published, in Toronto + 100 km
-- select title, deadline from opportunities
-- where status = 'published'
--   and st_dwithin(geog, st_setsrid(st_makepoint(-79.3832, 43.6532), 4326)::geography, 100000);
