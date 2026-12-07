-- CARA: stored assessments (one row per /assess or /demo/snapshot call that asks to be stored).
--
-- Who can do what:
--   * The FastAPI backend writes and reads with the project's SECRET (service-role) key, which bypasses RLS. That key
--     lives only in backend/.env on the server and never in frontend code.
--   * Row-level security is ON. Signed-in users may only READ their own rows (when authentication is added);
--     anonymous clients can do nothing. No client can insert, update or delete.
--
-- Data minimisation: the snapshot holds self-reported driver inputs (mood, fatigue, optional sleep / heart rate).
-- Only what the assessment used is stored; demo rows are flagged with is_demo.

create table public.assessments (
    id                uuid primary key default gen_random_uuid(),
    created_at        timestamptz not null default now(),
    user_id           uuid references auth.users (id) on delete cascade,   -- null until sign-in exists
    snapshot_schema   text not null,
    api_version       text not null,
    is_demo           boolean not null default false,
    driver_mode       text not null check (driver_mode in ('reported', 'reported+model')),
    priority          smallint not null check (priority between 1 and 5),
    recommendation    text not null check (recommendation in
                          ('Emergency Alert', 'Take Rest', 'Slow Down', 'Vehicle Service', 'Safe Driving')),
    vhs               numeric(5, 1) not null check (vhs between 0 and 100),
    ers               numeric(5, 1) not null check (ers between 0 and 100),
    reported_mood     text not null check (reported_mood in ('Normal', 'Happy', 'Tired', 'Angry', 'Stressed')),
    wellness_class    text check (wellness_class in ('normal', 'stressed_agitated', 'fatigued', 'high_risk')),
    explanation_facts jsonb not null,
    snapshot          jsonb not null
);

comment on table public.assessments is
    'CARA assessments: twin outputs + deterministic Table II decision. Advisory research prototype; not a diagnosis.';

create index assessments_created_at_idx on public.assessments (created_at desc);
create index assessments_user_created_idx on public.assessments (user_id, created_at desc);

alter table public.assessments enable row level security;

create policy "Users can read their own assessments"
    on public.assessments for select
    to authenticated
    using ((select auth.uid()) = user_id);
