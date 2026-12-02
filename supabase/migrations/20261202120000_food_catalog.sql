-- Lifesum-style logging: a searchable food catalogue with household servings,
-- one food_log row per logged food (amount + unit), and per-user favourites.

-- ---------------------------------------------------------------------------
-- Catalogue: Livsmedelsverket's generic foods + Open Food Facts products
-- cached on first barcode scan. Values are per 100 g; servings is a list of
-- {unit, label_sv, label_en, grams} with grams for ONE unit. name_* are the
-- source's official names ("Hårt bröd fullkorn råg ..."); display_* are the
-- everyday names shown in the app ("Knäckebröd, fullkorn") and aliases holds
-- extra search words.
-- ---------------------------------------------------------------------------
create table if not exists hearth.foods (
    id            bigserial primary key,
    source        text not null check (source in ('slv', 'off')),
    source_id     text not null,
    name_sv       text not null,
    name_en       text,
    display_sv    text,
    display_en    text,
    aliases       text,
    brand         text,
    food_group    text,
    liquid        boolean not null default false,
    kcal          numeric(7,1) not null check (kcal >= 0),
    protein_g     numeric(6,1) not null default 0,
    carbs_g       numeric(6,1) not null default 0,
    fat_g         numeric(6,1) not null default 0,
    servings      jsonb not null default '[]'::jsonb,
    default_unit  text not null default 'g',
    updated_at    timestamptz not null default now(),
    unique (source, source_id)
);

create index if not exists foods_name_sv_trgm on hearth.foods using gin (name_sv public.gin_trgm_ops);
create index if not exists foods_name_en_trgm on hearth.foods using gin (name_en public.gin_trgm_ops);
create index if not exists foods_brand_trgm   on hearth.foods using gin (brand public.gin_trgm_ops);
create index if not exists foods_display_sv_trgm on hearth.foods using gin (display_sv public.gin_trgm_ops);
create index if not exists foods_aliases_trgm on hearth.foods using gin (aliases public.gin_trgm_ops);

alter table hearth.foods enable row level security;
drop policy if exists foods_read on hearth.foods;
create policy foods_read on hearth.foods for select to authenticated using (true);
grant select on hearth.foods to authenticated;
grant all on hearth.foods to service_role;
grant usage, select on sequence hearth.foods_id_seq to service_role;

-- ---------------------------------------------------------------------------
-- food_log: one row per food. `food` is a snapshot (name, per100, servings)
-- so history never changes when the catalogue does; grams = amount × the
-- unit's grams, and the kcal/macro columns are recomputed server-side.
-- ---------------------------------------------------------------------------
alter table hearth.food_log
    add column if not exists food   jsonb,
    add column if not exists amount numeric(8,2),
    add column if not exists unit   text,
    add column if not exists grams  numeric(8,1);

alter table hearth.food_log drop constraint if exists food_log_source_check;
alter table hearth.food_log add constraint food_log_source_check
    check (source in ('text', 'photo', 'manual', 'recipe', 'search', 'barcode'));

-- ---------------------------------------------------------------------------
-- Favourites: a food snapshot plus the portion it is usually logged with.
-- ---------------------------------------------------------------------------
create table if not exists hearth.food_favorites (
    user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
    food_key    text not null,
    food        jsonb not null,
    amount      numeric(8,2) not null check (amount > 0),
    unit        text not null,
    created_at  timestamptz not null default now(),
    primary key (user_id, food_key)
);

alter table hearth.food_favorites enable row level security;
drop policy if exists food_favorites_own on hearth.food_favorites;
create policy food_favorites_own on hearth.food_favorites
    for all to authenticated
    using (user_id = auth.uid()) with check (user_id = auth.uid());
grant select, insert, update, delete on hearth.food_favorites to authenticated;
grant all on hearth.food_favorites to service_role;
