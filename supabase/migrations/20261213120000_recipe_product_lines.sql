-- Recipe lines can point at a product from the shared food list (ADR 0001):
-- a product, an amount in one of its units (including g) and the recipe's own
-- wording. Legacy lines keep their USDA food and grams; old rows are not
-- migrated. A recipe may hold the same product (or USDA food) on two lines.

alter table hearth.recipe_ingredients
    add column if not exists food_id bigint references hearth.foods(id),
    add column if not exists amount  numeric(10,2) check (amount > 0),
    add column if not exists unit    text,
    add column if not exists label   text;

alter table hearth.recipe_ingredients alter column fdc_id drop not null;
alter table hearth.recipe_ingredients alter column quantity_g drop not null;

-- The inline unique (recipe_id, fdc_id) got a generated name; drop it by shape.
do $$
declare c record;
begin
    for c in
        select conname from pg_constraint
        where conrelid = 'hearth.recipe_ingredients'::regclass and contype = 'u'
    loop
        execute format('alter table hearth.recipe_ingredients drop constraint %I', c.conname);
    end loop;
end;
$$;

alter table hearth.recipe_ingredients
    add constraint recipe_ingredients_product_or_legacy check (
        (food_id is not null and amount is not null and unit is not null and fdc_id is null)
        or (food_id is null and fdc_id is not null and quantity_g is not null)
    );

create index if not exists idx_recipe_ingredients_food
    on hearth.recipe_ingredients (food_id);
