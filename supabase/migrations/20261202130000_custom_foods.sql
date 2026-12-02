-- Products entered by hand from a package label, when a barcode isn't in Open
-- Food Facts or a search finds nothing. source_id is the barcode when there is
-- one (so the next scan finds it), otherwise a generated id.
alter table hearth.foods drop constraint if exists foods_source_check;
alter table hearth.foods add constraint foods_source_check
    check (source in ('slv', 'off', 'custom'));

alter table hearth.foods
    add column if not exists created_by uuid references auth.users(id) on delete set null;
