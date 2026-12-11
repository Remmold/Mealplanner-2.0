-- A tick's line key carries at most 10 digits, as the API accepts, so the
-- key's id always has a bounded size.

alter table hearth.shopping_checks drop constraint shopping_checks_line_key_format;
alter table hearth.shopping_checks
    add constraint shopping_checks_line_key_format check (line_key ~ '^(fdc|food):[0-9]{1,10}$');
