# 03: Product lines on the shopping list

**What to build:** A recipe line can point at a product (with amount, unit and its own wording), and a recipe holding such lines puts store products on the shopping list in whole packs, whole pieces or grams. Every place that reads recipe lines copes with both product lines and legacy lines (ADR 0001). No chat creation yet: the tests and the smoke create product-line recipes directly.

**Blocked by:** 02

**Status:** built — Plan tab shopping panel, hidden recipe editor, cook mode and hidden Shopping tab need a look at the running app with a product-line recipe

Spec rules, word for word:
- "The existing recipe-line table gains: product reference (→ the shared food list, by its id), amount, unit (one of the product's unit codes, including `g`), and label (the recipe's own wording, text). The USDA food and grams columns become nullable. The one-line-per-(recipe, USDA food) uniqueness is dropped. A check constraint requires each line to be either a product line (product, amount, unit set) or a legacy line (USDA food, grams set). Old rows are not migrated. Row security stays "member of the recipe's household"."
- "amount × the grams of that unit in the product's units (`g` = 1). Computed on read from the product's current units, not stored. A unit the product no longer has makes the line fall back to grams only if the unit is `g`; otherwise the line is reported as unresolvable (shown with its label and amount, no grams, never dropped)."
- "One module owns recipe lines: validating a proposed line set, resolving lines to grams and kcal, and turning a range's lines into shopping list lines. Every reader (shopping list, the agent's recipe view, recipe API, export) goes through it."
- "For a date range: product lines are summed per product id in grams (× portions ÷ recipe servings); the display unit is the product's pack (`forp`) if it has one, else its piece unit (`st`), else `g`; quantity = ceil(grams ÷ unit grams), grams = ceil to 10 g. The line shows the product's display name and "(N g)" next to packs/pieces. Legacy lines and always-buy items keep today's path unchanged (USDA canonicalisation, units cache, catalogue names). Product lines and legacy lines are never merged with each other. Category for a product line: from the product's food group, else "Övrigt"."

- [x] A new migration makes the recipe-line table changes above; applied on the local test database, it accepts a product line, a legacy line, and two lines of the same product in one recipe, and rejects a line that is neither.
- [x] The shared recipe-line core exists as pure code (plain data in, lines out) and the shopping list uses it for product lines; legacy and always-buy lines are unchanged.
- [x] Shopping list product lines: key `food:<id>`, `food_id` set, `fdc_id` null, product display name, quantity and unit per the rule above, "(N g)" next to packs/pieces, category per the rule above.
- [x] Unit tests (spec "Seam 1"): pack rounding (e.g. 600 g of a 300 g pack → 2 förp (600 g); 301 g → 2 förp), pieces when no pack, grams rounded up to 10 g when neither, scaling by portions ÷ servings, two lines of one product in one recipe summed, the same product across two recipes summed, two different products never merged, a product line and a legacy line never merged, an unresolvable unit kept with label and amount, line keys.
- [x] Andreas's three dishes from the design doc (`.design/product-based-shopping-list.md`, "His dishes") are a test fixture with their expected list over one week: separate lines for béarnaise and kebabsås, nachochips (not taco shells), whole packs throughout, nothing he has at home.
- [x] The agent's recipe view shows each product line's label, amount, unit and product name; legacy lines show as today.
- [x] The recipe API returns product lines (label, amount, unit, product id and name) beside legacy lines; the account export includes the new columns.
- [ ] The hidden recipe editor, the cook mode and the hidden Shopping tab do not crash on a recipe with product lines (they may show label and amount only). _Built and type-checked (product lines shown read-only as label + amount + unit; the editor's save keeps product lines); needs a person at the running app._
- [ ] The Plan tab's shopping panel renders product lines (name, quantity, unit, grams) and ticks them by key. _Built and type-checked; the list data and tick-by-key are proven by the smoke; the screen itself needs a person at the running app._
- [x] The smoke script also inserts a product-line recipe directly, puts it on the calendar on a far-past range, and asserts the product lines on the list, then cleans up.
- [x] Dev tier green; the frontend type check passes.
