-- Weekly shopping flow: per-night headcount ("both" / "just me") and shopping
-- tick-offs shared by everyone in the household.

create table if not exists hearth.day_eaters (
    household_id  uuid not null references public.households(id) on delete cascade,
    plan_date     date not null,
    eaters        smallint not null check (eaters between 1 and 10),
    primary key (household_id, plan_date)
);

create table if not exists hearth.shopping_checks (
    household_id  uuid not null references public.households(id) on delete cascade,
    range_key     text not null,
    fdc_id        integer not null,
    checked_by    uuid,
    checked_at    timestamptz not null default now(),
    primary key (household_id, range_key, fdc_id)
);

alter table hearth.day_eaters      enable row level security;
alter table hearth.shopping_checks enable row level security;

create policy day_eaters_all_in_household on hearth.day_eaters
    for all to authenticated
    using      (public.is_member_of(household_id))
    with check (public.is_member_of(household_id));

create policy shopping_checks_all_in_household on hearth.shopping_checks
    for all to authenticated
    using      (public.is_member_of(household_id))
    with check (public.is_member_of(household_id));

grant select, insert, update, delete on hearth.day_eaters, hearth.shopping_checks to authenticated;
grant all on hearth.day_eaters, hearth.shopping_checks to service_role;
