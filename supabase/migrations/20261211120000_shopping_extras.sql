-- Free-text items for a week's shopping list that don't come from a planned
-- dinner ("milk", "toilet paper"), added in the app or proposed by the agent.
-- Keyed by the Mon–Sun week they belong to; a list for any date range shows
-- the extras of every week it touches. Ticked state lives on the row.

create table if not exists hearth.shopping_extras (
    id            uuid primary key default gen_random_uuid(),
    household_id  uuid not null references public.households(id) on delete cascade,
    week_start    date not null check (extract(isodow from week_start) = 1),
    name          text not null check (length(name) between 1 and 120),
    quantity      text check (length(quantity) <= 40),
    checked       boolean not null default false,
    created_by    uuid,
    created_at    timestamptz not null default now()
);

create index if not exists idx_shopping_extras_week
    on hearth.shopping_extras (household_id, week_start);

alter table hearth.shopping_extras enable row level security;

create policy shopping_extras_all_in_household on hearth.shopping_extras
    for all to authenticated
    using      (public.is_member_of(household_id))
    with check (public.is_member_of(household_id));

grant select, insert, update, delete on hearth.shopping_extras to authenticated;
grant all on hearth.shopping_extras to service_role;
