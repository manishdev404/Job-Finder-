-- Job Radar tables in Supabase. Run once: Supabase dashboard -> SQL Editor ->
-- paste this file -> Run. Running it again is harmless.
--
-- The laptop (Python, jobradar/cloud.py) is the only writer of the tables it
-- pushes from its local jobradar.db. The Next.js app on Vercel reads them, and
-- writes only status_changes: a status set online, which the laptop takes in.
-- Both use the service_role key, from the server side only, so Row Level
-- Security is on with no policies: the public anon key can read nothing.
-- Columns mirror jobradar/store.py; times are Unix seconds, as there.

create table if not exists companies (
    id              bigint primary key,          -- the laptop's id
    name            text not null,
    board           text not null default 'other',
    slug            text not null default '',
    careers_url     text not null default '',
    domain          text not null default '',
    source          text not null default '',
    enabled         integer not null default 1,
    note            text not null default '',
    india_jobs      integer,
    india_tech_jobs integer,
    checked_at      double precision,
    added_at        double precision not null
);
create index if not exists companies_name on companies (lower(name));

create table if not exists jobs (
    id              text primary key,
    company         text not null,
    title           text not null,
    url             text,
    location        text,
    source          text,
    posted_at       double precision,
    first_seen      double precision not null,
    closed_at       double precision,
    score           integer,
    reason          text,
    domain          text,
    breakdown       text,                        -- JSON, as saved locally
    description     text,
    experience      text,
    role            text,
    role_rank       integer,
    role_bonus      double precision not null default 0,
    work_mode       text,
    employment_type text,
    salary          text,
    closes_at       double precision,
    first_posted    double precision,
    years_min       integer,
    years_max       integer,
    skills          text,
    skills_nice     text
);
create index if not exists jobs_open on jobs (closed_at, score desc);

create table if not exists applications (
    id          bigint primary key,              -- the laptop's id
    job_id      text,
    company     text not null,
    title       text not null default '',
    url         text not null default '',
    status      text not null default 'applied',
    applied_at  double precision,
    updated_at  double precision not null,
    notes       text not null default '',
    source      text not null default 'manual',
    location    text not null default '',
    experience  text not null default '',
    skills      text not null default '',
    applied_by  text not null default '',
    resume      text not null default '',
    proof       text not null default '',
    queued_at   double precision
);
create index if not exists applications_job on applications (job_id);

create table if not exists application_events (
    app_id  bigint not null,
    status  text not null,
    at      double precision not null,
    primary key (app_id, status, at)
);

-- What the jobs page shows around the grid, worked out on the laptop: the
-- company list, crawl summaries, score threshold, your resume's profile and
-- skills. key = 'state' | 'profile' | 'skills'.
create table if not exists meta (
    key        text primary key,
    value      jsonb not null,
    updated_at timestamptz not null default now()
);

-- A status set on the online copy: only the three that go to the Google
-- Sheet. The laptop takes each into jobradar.db at its next sync and stamps
-- taken_at; until then the online page shows it over the synced status.
create table if not exists status_changes (
    id        bigint generated always as identity primary key,
    job_id    text,                          -- set on a job (jobs page)
    app_id    bigint,                        -- or on a History row: the laptop's id
    status    text not null check (status in ('applied', 'sheet_draft', 'sheet_sapna')),
    at        double precision not null,     -- when it was set
    taken_at  double precision,              -- when the laptop took it
    check (job_id is not null or app_id is not null)
);
create index if not exists status_changes_open on status_changes (taken_at);

alter table companies          enable row level security;
alter table jobs               enable row level security;
alter table applications       enable row level security;
alter table application_events enable row level security;
alter table meta               enable row level security;
alter table status_changes     enable row level security;
