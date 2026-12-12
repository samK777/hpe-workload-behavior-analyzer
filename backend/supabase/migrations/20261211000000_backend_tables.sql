-- Backend tables: jobs, incidents, fixes, rollbacks, optimiser_results.
-- Only the backend (service role key) reads and writes them. RLS is on with no policies,
-- so the public anon key can read or write nothing.

create table if not exists public.jobs (
  id          uuid primary key default gen_random_uuid(),
  kind        text not null check (kind in ('optimise', 'fix')),
  status      text not null check (status in ('queued', 'running', 'done', 'failed')),
  params      jsonb not null default '{}'::jsonb,
  result      jsonb,
  error       text,
  simulated   boolean not null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists jobs_created_at_idx on public.jobs (created_at desc);

create table if not exists public.incidents (
  id          uuid primary key default gen_random_uuid(),
  source      text not null default 'auto' check (source in ('auto', 'chat', 'manual')),
  scenario    text,
  severity    text check (severity in ('low', 'medium', 'high')),
  telemetry   jsonb,
  diagnosis   jsonb,
  created_at  timestamptz not null default now()
);
create index if not exists incidents_created_at_idx on public.incidents (created_at desc);

create table if not exists public.fixes (
  id               uuid primary key default gen_random_uuid(),
  incident_id      uuid references public.incidents (id) on delete set null,
  container        text not null,
  scenario         text,
  severity         text check (severity in ('low', 'medium', 'high')),
  source           text,
  settings         jsonb not null,
  previous         jsonb not null,
  enforced         jsonb,
  status           text not null check (status in ('applying', 'kept', 'rolled_back')),
  stress_before    double precision,
  stress_after     double precision,
  recovered        boolean,
  recovery_time_s  double precision,
  simulated        boolean not null default false,
  created_at       timestamptz not null default now(),
  finished_at      timestamptz
);
create index if not exists fixes_created_at_idx on public.fixes (created_at desc);
create index if not exists fixes_incident_id_idx on public.fixes (incident_id);

create table if not exists public.rollbacks (
  id          uuid primary key default gen_random_uuid(),
  fix_id      uuid not null references public.fixes (id) on delete cascade,
  container   text not null,
  reason      text not null,
  restored    jsonb,
  created_at  timestamptz not null default now()
);
create index if not exists rollbacks_fix_id_idx on public.rollbacks (fix_id);

create table if not exists public.optimiser_results (
  id             uuid primary key default gen_random_uuid(),
  job_id         uuid references public.jobs (id) on delete set null,
  scenario       text not null,
  severity       text not null check (severity in ('low', 'medium', 'high')),
  method         text not null check (method in ('random', 'bo', 'ga')),
  budget         integer not null,
  seed           integer not null,
  best_settings  jsonb not null,
  predicted      jsonb not null,
  simulated      boolean not null default true,
  created_at     timestamptz not null default now()
);
create index if not exists optimiser_results_job_id_idx on public.optimiser_results (job_id);
create index if not exists optimiser_results_lookup_idx on public.optimiser_results (scenario, severity, created_at desc);

alter table public.jobs enable row level security;
alter table public.incidents enable row level security;
alter table public.fixes enable row level security;
alter table public.rollbacks enable row level security;
alter table public.optimiser_results enable row level security;
