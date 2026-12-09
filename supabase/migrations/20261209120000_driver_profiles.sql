-- CARA: one profile per signed-in driver (display name, vehicle name, avatar photo, app settings).
--
-- Who can do what (same model as public.assessments):
--   * The FastAPI backend reads and writes with the SECRET key (bypasses RLS). It only ever touches the row of the
--     driver whose access token it has just verified with Supabase Auth.
--   * Row-level security is ON. A signed-in user may only READ their own row; anonymous clients can do nothing.
--     No client can write directly.
--
-- The avatar is stored as a small data URL (the browser crops it to a square and shrinks it to 256 x 256 JPEG before
-- upload, typically 15-40 KB). The size check below is a hard limit; the API checks the image type too.

create table public.driver_profiles (
    user_id          uuid primary key references auth.users (id) on delete cascade,
    login_id         text not null,
    display_name     text not null default '' check (char_length(display_name) <= 60),
    vehicle_name     text not null default '' check (char_length(vehicle_name) <= 60),
    avatar_data_url  text check (avatar_data_url is null or char_length(avatar_data_url) <= 400000),
    settings         jsonb not null default '{}'::jsonb,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);

comment on table public.driver_profiles is
    'CARA driver profile: display name, vehicle name, avatar (data URL) and app settings. Written only by the API.';

alter table public.driver_profiles enable row level security;

create policy "Users can read their own profile"
    on public.driver_profiles for select
    to authenticated
    using ((select auth.uid()) = user_id);
