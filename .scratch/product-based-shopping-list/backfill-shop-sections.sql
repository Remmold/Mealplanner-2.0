-- One-off (2026-12-11): store sections for Andreas's chat-created products.
-- Only custom products with no section on recipes planned 11-17 Dec (his list).
-- Run after migration 20261215120000 on live:
--   ssh hostup 'docker exec -i appstack-db psql -U postgres -d apps -v ON_ERROR_STOP=1' < this file
begin;

create temp table picks on commit drop as
select f.id, f.name_sv,
  case
    when f.name_sv ilike '%tacosås%' or f.name_sv ilike '%kebab%'
      or f.name_sv ilike '%béarnaise%' or f.name_sv ilike '%bearnaise%' then 'sauces'
    when f.name_sv ilike '%tortilla%' then 'bread'
    when f.name_sv ilike '%nacho%' then 'snacks'
    when f.name_sv ilike '%gräddfil%' then 'dairy'
    when f.name_sv ilike '%ost%' then 'cheese'
    when f.name_sv ilike '%lövbiff%' then 'meat'
    when f.name_sv ilike '%tomat%' or f.name_sv ilike '%kål%' then 'produce'
  end as section
from hearth.foods f
where f.source = 'custom' and f.shop_section is null
  and f.id in (
    select ri.food_id from hearth.recipe_ingredients ri
    join hearth.meal_plan_entries e on e.recipe_id = ri.recipe_id
    where ri.food_id is not null and e.plan_date between '2026-12-11' and '2026-12-17'
  );

select id, name_sv, coalesce(section, '?? unmatched') as section from picks order by section, name_sv;

update hearth.foods f set shop_section = p.section
from picks p where f.id = p.id and p.section is not null;

commit;
