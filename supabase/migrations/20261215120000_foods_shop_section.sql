-- The store section the shopping list puts a product under, picked when the
-- chat creates it. Null: worked out from the Livsmedelsverket food group, else
-- other (api/store_sections.py).
alter table hearth.foods add column if not exists shop_section text;
