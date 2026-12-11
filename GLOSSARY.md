# Mealplanner

A personal calorie tracker with a week planner: dinners on a calendar, recipes for them, and a shopping list built from both.

## Language

**Product**:
A food from the shared food list (Swedish food database, scanned products, or one a user created), with per-100 g values and its own units such as a pack.
_Avoid_: ingredient (for the product itself), item, food item

**Recipe line**:
One row of a recipe: a product, an amount in one of that product's units, and the recipe's own wording for it.
_Avoid_: ingredient row

**Legacy line**:
A recipe line that points at a USDA food and grams instead of a product; older recipes and the non-chat ways of making recipes still produce these.
_Avoid_: old ingredient

**Pack**:
The size a product is sold in ("förp"); the shopping list counts whole packs.
_Avoid_: package, container

**Shopping list line**:
One thing to buy for a date range: the summed amount of one identical product (or one legacy food), shown in whole packs, whole pieces or grams.
_Avoid_: shopping item

**Extra**:
A free-text thing to buy that belongs to one Mon–Sun week, added by hand or by the agent.

**Always-buy item**:
A food from the household's template that appears on every shopping list.
_Avoid_: staple
