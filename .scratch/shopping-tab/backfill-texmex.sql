-- One-off (2026-12-11): move Andreas's Tex-Mex products into the new texmex
-- section (his picks: tortillabröd, nachochips, tacokrydda, tacosås, dippmix).
-- Run after the texmex deploy:
--   ssh hostup 'docker exec -i appstack-db psql -U postgres -d apps -v ON_ERROR_STOP=1' < this file
begin;

create temp table picks on commit drop as
select f.id, f.name_sv, f.shop_section as was
from hearth.foods f
where f.source = 'custom'
  and (f.name_sv ilike '%tortilla%' or f.name_sv ilike '%nacho%'
       or f.name_sv ilike 'tacokrydda%' or f.name_sv ilike 'tacosås%'
       or f.name_sv ilike 'dippmix%');

select id, name_sv, was from picks order by name_sv;

update hearth.foods f set shop_section = 'texmex' from picks p where f.id = p.id;

commit;
