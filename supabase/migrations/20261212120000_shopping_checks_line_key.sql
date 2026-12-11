-- Shopping list ticks are keyed by the list line ("fdc:<id>" for legacy and
-- always-buy lines, "food:<id>" for product lines) instead of a USDA food id,
-- so two different products never share a tick. Existing ticks become
-- "fdc:<id>".
--
-- fdc_id stays (nullable) only so a backend that still writes and reads ticks
-- by fdc_id keeps working while this migration is live before the new backend
-- starts: the trigger fills whichever of the two the writer left out, and the
-- unique index is the conflict target its upsert names. Drop both, and the
-- column, once no such backend runs.

alter table hearth.shopping_checks add column if not exists line_key text;

update hearth.shopping_checks set line_key = 'fdc:' || fdc_id where line_key is null;

alter table hearth.shopping_checks alter column line_key set not null;
alter table hearth.shopping_checks
    add constraint shopping_checks_line_key_format check (line_key ~ '^(fdc|food):[0-9]+$');

alter table hearth.shopping_checks drop constraint shopping_checks_pkey;
alter table hearth.shopping_checks add primary key (household_id, range_key, line_key);

alter table hearth.shopping_checks alter column fdc_id drop not null;
create unique index if not exists shopping_checks_fdc_compat
    on hearth.shopping_checks (household_id, range_key, fdc_id);

create or replace function hearth.shopping_checks_fill_keys()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    if new.line_key is null and new.fdc_id is not null then
        new.line_key := 'fdc:' || new.fdc_id;
    elsif new.fdc_id is null and new.line_key like 'fdc:%' then
        new.fdc_id := substr(new.line_key, 5)::integer;
    end if;
    return new;
end;
$$;

create trigger shopping_checks_fill_keys
    before insert on hearth.shopping_checks
    for each row execute function hearth.shopping_checks_fill_keys();
