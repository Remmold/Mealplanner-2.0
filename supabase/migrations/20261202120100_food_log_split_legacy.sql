-- Convert the first release's multi-item food_log entries into one row per
-- food (amount + unit). Runs after 20261202120000_food_catalog.sql.

-- Split the old multi-item entries into one row per item. The first release
-- stored `items` double-encoded (a JSON string holding the array), so unwrap
-- that first. Idempotent: converted rows have food set and items = [].
with legacy as (
    select l.*,
           case when jsonb_typeof(l.items) = 'string' then (l.items #>> '{}')::jsonb
                else l.items end as arr
    from hearth.food_log l
    where l.food is null
),
expanded as (
    select legacy.*, x.it, x.ord
    from legacy, jsonb_array_elements(legacy.arr) with ordinality as x(it, ord)
    where jsonb_typeof(legacy.arr) = 'array' and jsonb_array_length(legacy.arr) > 0
)
insert into hearth.food_log
    (user_id, eaten_on, slot, title, items, kcal, protein_g, carbs_g, fat_g, source,
     created_at, food, amount, unit, grams)
select
    e.user_id, e.eaten_on, e.slot, e.it->>'name', '[]'::jsonb,
    round((e.it->'per100'->>'kcal')::numeric      * (e.it->>'grams')::numeric / 100, 1),
    round((e.it->'per100'->>'protein_g')::numeric * (e.it->>'grams')::numeric / 100, 1),
    round((e.it->'per100'->>'carbs_g')::numeric   * (e.it->>'grams')::numeric / 100, 1),
    round((e.it->'per100'->>'fat_g')::numeric     * (e.it->>'grams')::numeric / 100, 1),
    e.source,
    e.created_at + e.ord * interval '1 millisecond',
    jsonb_build_object(
        'key', case when e.it->>'fdc_id' is not null then 'usda:' || (e.it->>'fdc_id')
                    else 'est:' || lower(e.it->>'name') end,
        'name', e.it->>'name',
        'per100', e.it->'per100',
        'servings', jsonb_build_array(
            jsonb_build_object('unit', 'g', 'label_sv', 'g', 'label_en', 'g', 'grams', 1)),
        'default_unit', 'g',
        'estimated', coalesce((e.it->>'estimated')::boolean, true)
    ),
    (e.it->>'grams')::numeric, 'g', (e.it->>'grams')::numeric
from expanded e;

delete from hearth.food_log l
where l.food is null
  and jsonb_typeof(case when jsonb_typeof(l.items) = 'string' then (l.items #>> '{}')::jsonb
                        else l.items end) = 'array'
  and jsonb_array_length(case when jsonb_typeof(l.items) = 'string' then (l.items #>> '{}')::jsonb
                              else l.items end) > 0;
