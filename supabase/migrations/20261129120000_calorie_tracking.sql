-- Calorie tracking: body profile, weight log and food log.
--
-- These are per USER, not per household — a calorie target is personal even
-- when the household (recipes, shopping) is shared. RLS is simply
-- user_id = auth.uid().
--
-- A food_log row is one logged meal; `items` holds the itemised breakdown
-- ([{name, grams, fdc_id, kcal, protein_g, carbs_g, fat_g, estimated}]) and
-- the kcal/macro columns are its totals, denormalised so a day's sum is one
-- cheap aggregate.

create table if not exists hearth.body_profiles (
    user_id              uuid primary key references auth.users(id) on delete cascade,
    sex                  text check (sex in ('male', 'female')),
    birth_year           integer check (birth_year between 1900 and 2100),
    height_cm            numeric(5,1) check (height_cm between 100 and 250),
    activity             text not null default 'light'
                         check (activity in ('sedentary', 'light', 'moderate', 'active', 'very_active')),
    goal_weight_kg       numeric(5,1) check (goal_weight_kg between 30 and 300),
    weekly_loss_kg       numeric(3,2) not null default 0.5 check (weekly_loss_kg between 0 and 1),
    kcal_target_override integer check (kcal_target_override between 800 and 6000),
    updated_at           timestamptz not null default now()
);

create table if not exists hearth.weight_log (
    user_id    uuid not null references auth.users(id) on delete cascade,
    logged_on  date not null,
    weight_kg  numeric(5,1) not null check (weight_kg between 20 and 400),
    primary key (user_id, logged_on)
);

create table if not exists hearth.food_log (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
    eaten_on    date not null,
    slot        text not null check (slot in ('breakfast', 'lunch', 'dinner', 'snack')),
    title       text not null,
    items       jsonb not null default '[]'::jsonb,
    kcal        numeric(7,1) not null check (kcal >= 0),
    protein_g   numeric(6,1) not null default 0,
    carbs_g     numeric(6,1) not null default 0,
    fat_g       numeric(6,1) not null default 0,
    source      text not null check (source in ('text', 'photo', 'manual', 'recipe')),
    created_at  timestamptz not null default now()
);

create index if not exists idx_food_log_user_day on hearth.food_log (user_id, eaten_on);

alter table hearth.body_profiles enable row level security;
alter table hearth.weight_log    enable row level security;
alter table hearth.food_log      enable row level security;

drop policy if exists body_profiles_own on hearth.body_profiles;
create policy body_profiles_own on hearth.body_profiles
    for all to authenticated
    using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists weight_log_own on hearth.weight_log;
create policy weight_log_own on hearth.weight_log
    for all to authenticated
    using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists food_log_own on hearth.food_log;
create policy food_log_own on hearth.food_log
    for all to authenticated
    using (user_id = auth.uid()) with check (user_id = auth.uid());

grant select, insert, update, delete on hearth.body_profiles, hearth.weight_log, hearth.food_log
    to authenticated;
grant all on hearth.body_profiles, hearth.weight_log, hearth.food_log to service_role;
