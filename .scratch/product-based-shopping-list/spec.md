# Spec: Product-based recipe lines and shopping list

**Status:** ready-for-agent
**Branch:** feature/product-based-shopping-list · **Base commit:** b667963
**Decisions:** grilling 2026-12-11 (Q1–Q9, all accepted) · ADR 0001 · `GLOSSARY.md` · background in `.design/product-based-shopping-list.md`

## Problem Statement

When Andreas plans the week's dinners in chat and opens the shopping list, the list names the wrong things and the wrong amounts. A recipe only remembers a USDA food and a number of grams, so "1 påse nachochips" becomes "Taco shells 200 g", the premixed grated cheese becomes "Cheddar 150 g", two different sauces merge into one "Majonnäs 370 g", four packs of tomatoes become "Körsbärstomater 20 st", and a line whose USDA food is already in the recipe silently disappears (the chips dip mix). He can't shop from that list, so today he types the whole shop in by hand as extras.

## Solution

A recipe made in chat is built from real products in the shared food list: the agent picks an existing product for each line or writes a new one (name, pack size, per-100 g values, estimated when there's no label). Andreas sees every line, with its product and any new products marked, on one approval card; accepting creates the new products and the recipe together. The shopping list then names each product as it is in the store and counts whole packs (or whole pieces, or grams when the product has neither), merges only identical products, and keeps two lines of the same product in one recipe. Extras, always-buy items and ticking work as they do now. Wrong matches can be fixed from chat without regenerating the recipe. Recipe calories come from the same products the tracker logs.

## User Stories

1. As Andreas, I want each line of a chat-made recipe to point at a real product, so that the shopping list names what I actually buy.
2. As Andreas, I want the agent to search the food list the way the food search does and pick the product that matches what I said, so that "nachochips" is never turned into taco shells.
3. As Andreas, I want the agent to write a new product (name, pack size, per-100 g values, estimated if there's no label) when nothing in the list fits, so that a missing product is created instead of substituted.
4. As Andreas, I want the approval card for a recipe to list every line with its product name and amount, so that I can see what will land on my list before I accept.
5. As Andreas, I want new products marked "(ny produkt)" on that card, so that I know what is being created.
6. As Andreas, I want accepting the card to create the new products and the recipe together, all or nothing, so that a failure never leaves half a recipe or stray products.
7. As Andreas, I want the recipe to keep its own wording for each line ("1 påse nachochips"), so that I recognise my recipe when I read it back.
8. As Andreas, I want a recipe line's amount stored in one of the product's units (1 förp, 2 st, 300 g), so that recipes read like a shopping note.
9. As Andreas, I want two lines of the same product in one recipe to both be kept, so that nothing is silently dropped.
10. As Andreas, I want the shopping list to show each product's display name, so that the line reads like the store shelf ("Riven ost tacomix", not "Cheddar").
11. As Andreas, I want each product's amount over the date range summed in grams (scaled by the planned portions) and shown in whole packs when the product has a pack size, so that "2 förp (600 g)" tells me exactly what to pick up.
12. As Andreas, I want a product without a pack size shown in whole pieces when it has a piece unit, so that cucumbers read "2 st".
13. As Andreas, I want a product with neither shown in grams rounded up to the nearest 10 g, so that I never buy too little.
14. As Andreas, I want amounts always rounded up, never down or to halves, so that the list is whole store units.
15. As Andreas, I want only identical products merged on the list, so that béarnaise and kebabsås stay two lines.
16. As Andreas, I want a product line and an old USDA line for a similar food to stay separate, so that nothing is merged by guesswork.
17. As Andreas, I want old recipes (USDA-based ones, Explore imports, week-wizard recipes) to keep showing on the list exactly as today, so that nothing I already plan with breaks.
18. As Andreas, I want my extras for a week to work exactly as today, so that the hand-typed shop keeps working.
19. As Andreas, I want always-buy items to work exactly as today, so that my template isn't disturbed.
20. As Andreas, I want ticking a line to tick that line only, so that two different products never share a tick.
21. As Andreas, I want the ticks I already made to survive the change, so that an open shop isn't reset.
22. As Andreas, I want ticks to show the same in the app and in the agent's list, so that whoever looks sees the same state.
23. As Andreas, I want the agent's shopping list to show product names and packs too, so that chat and the app agree.
24. As Andreas, I want the agent's recipe view to show each line's wording, product, amount and unit, so that I can spot a wrong match.
25. As Andreas, I want to tell the agent to swap a line's product, change its amount or unit, remove a line or add a line (with a new product if needed), all on one approval card, so that I can fix a recipe without regenerating it.
26. As Andreas, I want the kcal per portion of a product-based recipe to come from its products, so that it matches what the tracker logs.
27. As Andreas, I want that kcal per portion shown in the agent's recipe view and on the recipe's approval card, so that I see it when I decide.
28. As Andreas, I want new products to be findable in the food search like any product created in the tracker, so that I can log them as food too.
29. As Andreas, I want a recipe line pointing at a product I have at home not to be added by the agent in the first place, so that nothing I have stays on the list (the agent leaves it out; there is no at-home filter).
30. As a developer, I want every reader of recipe lines (list, recipe view, nutrition, export) to handle both product lines and legacy lines, so that ADR 0001 holds.

## Implementation Decisions

- **Recipe lines (schema).** The existing recipe-line table gains: product reference (→ the shared food list, by its id), amount, unit (one of the product's unit codes, including `g`), and label (the recipe's own wording, text). The USDA food and grams columns become nullable. The one-line-per-(recipe, USDA food) uniqueness is dropped. A check constraint requires each line to be either a product line (product, amount, unit set) or a legacy line (USDA food, grams set). Old rows are not migrated. Row security stays "member of the recipe's household".
- **Grams of a product line.** amount × the grams of that unit in the product's units (`g` = 1). Computed on read from the product's current units, not stored. A unit the product no longer has makes the line fall back to grams only if the unit is `g`; otherwise the line is reported as unresolvable (shown with its label and amount, no grams, never dropped).
- **Shared core.** One module owns recipe lines: validating a proposed line set, resolving lines to grams and kcal, and turning a range's lines into shopping list lines. Every reader (shopping list, the agent's recipe view, recipe API, export) goes through it.
- **Creating a recipe in chat.** The prompt-only "generate recipe" chat action is replaced by "create recipe" whose proposal carries: name, servings, instructions, meal type, and lines. Each line is `{label, amount, unit, product}` where product is either an existing food key from the food search (`slv:`/`off:`/`custom:`) or a new product `{name, brand?, package_g?, portion_g?, kcal_per_100g, protein/carbs/fat_per_100g, is_drink?}`, validated with the same bounds as creating a product in the tracker. A food key of an earlier estimate (`est:`) is not a product; the agent must write it as a new product.
- **The approval card** (in-app chat card and MCP summary) lists every line as "label — amount unit · product name", marks new products "(ny produkt)", and ends with kcal per portion.
- **Accepting** runs in one transaction: create each new product (shared, source custom, created by the user, as the tracker's create-product does), then the recipe and its lines; any failure rolls all of it back. A recipe image is still scheduled as now. No recipe-generation model call and no recipe-generation credit debit on this path.
- **Editing recipe lines in chat.** A new "edit recipe lines" action takes a recipe and a list of operations — swap product, set amount/unit, set label, remove line, add line (same line shape as create, new products allowed) — shown on one card and applied in one transaction. Only product lines are edited by swap/set; remove works on any line.
- **Shopping list lines.** For a date range: product lines are summed per product id in grams (× portions ÷ recipe servings); the display unit is the product's pack (`forp`) if it has one, else its piece unit (`st`), else `g`; quantity = ceil(grams ÷ unit grams), grams = ceil to 10 g. The line shows the product's display name and "(N g)" next to packs/pieces. Legacy lines and always-buy items keep today's path unchanged (USDA canonicalisation, units cache, catalogue names). Product lines and legacy lines are never merged with each other. Category for a product line: from the product's food group, else "Övrigt".
- **Line key and ticks.** Every shopping list line carries a key: `food:<id>` for products, `fdc:<id>` for legacy and always-buy lines. The ticks table gets a text key column replacing the USDA id in its primary key; existing ticks are converted to `fdc:<id>` in the migration. The tick endpoint, the agent's shopping list and the Plan tab's shopping panel use the key. The response keeps its current fields, plus `key` and `food_id` (nullable); legacy lines keep `fdc_id`.
- **Agent reads.** The agent's recipe view shows each line's label, amount, unit, product name (or USDA name for legacy lines) and kcal per portion; the agent's shopping list shows product names and the pack quantity.
- **Nutrition.** kcal (and protein/carbs/fat) per portion of a recipe whose lines are all product lines = Σ line grams × product per-100 g ÷ 100 ÷ servings. Recipe API output gains `kcal_per_portion` (null when any line is legacy or unresolvable). The hidden recipe editor's USDA total is unchanged.
- **Frontend.** The Plan tab's shopping panel renders product lines and ticks by `key`. The hidden recipe editor and the hidden Shopping tab must not crash on a recipe with product lines (they may show the label and amount only).
- **Untouched writers.** The week wizard, the hidden recipe editor, Explore imports and the recipe pool keep writing legacy lines.

## Testing Decisions

- Good tests assert what Andreas sees: the lines and amounts of a shopping list, the text of a card, what is saved after accept. Not internal helpers or SQL.
- **Seam 1 (main, pure):** the shared recipe-line core, called with plain data (recipe lines, products with units, portions, legacy totals). Unit tests with pytest in the style of the existing servings and shopping tests: packs/pieces/grams rounding, scaling by portions, identical-product merge only, two lines of one product summed, product vs legacy never merged, unresolvable units kept, line keys, kcal per portion. His three dishes from the design doc are encoded as a fixture and their expected list asserted.
- **Seam 2 (proposal shape, pure):** the create-recipe and edit-recipe-lines proposals: validation errors (bad unit, `est:` key, out-of-bound nutrition), card text with "(ny produkt)" and kcal per portion; every new kind has an executor in both adapters (existing parity test pattern).
- **Seam 3 (end to end, real DB):** runs against a throwaway local Postgres with every repo migration applied (ticket 01; the local settings' `127.0.0.1:5433` is another project's Postgres on this machine), and once more inside the live backend at the ship gate after the migrations are applied there. A smoke script in the style of the existing tracker smoke: as a given user, accept a create-recipe proposal with one new product and two lines of the same product, put it on the calendar on a far-past date range, read the shopping list through the same function the app and agent use, tick a line by key, edit a line, then clean up everything it made (recipe, calendar entries, ticks, the test product). Also proves the transaction rolls back when one new product is invalid.
- Dev tier per round: backend pytest + frontend build (type check).

## Out of Scope

- The week wizard, the hidden recipe editor, Explore imports and the recipe pool moving to products.
- Converting existing legacy recipes.
- The shopping list counting lunch entries as well as dinners.
- The hidden Shopping tab's on-device ticks.
- The never-wired staples exclusion.
- Making created products private to a user or household.
- An automatic "at home" filter (the agent leaves at-home items out of the recipe).

## Further Notes

- After deploy (push to main = deploy; needs Andreas's go), recreate his three dishes from the design doc with his products and put them on the calendar; remove the 7 Dec week's extras only if he asks.
- The migration must be applied on the live database before the backend that reads the new columns starts.
- Known issue seen in passing, not fixed here: storing a product whose source id already exists overwrites its values but not its creator.
