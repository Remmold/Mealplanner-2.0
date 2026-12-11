# 04: Create a recipe in chat from products

**What to build:** In the in-app chat and over MCP, the agent builds a recipe line by line from products: it picks an existing product from the food search or writes a new one. Andreas approves the whole recipe on one card that lists every line and marks new products; accepting creates the new products and the recipe together, all or nothing. The prompt-only "generate recipe" chat action is gone.

**Blocked by:** 03

**Status:** ready-for-agent

Spec rules, word for word:
- "The prompt-only "generate recipe" chat action is replaced by "create recipe" whose proposal carries: name, servings, instructions, meal type, and lines. Each line is `{label, amount, unit, product}` where product is either an existing food key from the food search (`slv:`/`off:`/`custom:`) or a new product `{name, brand?, package_g?, portion_g?, kcal_per_100g, protein/carbs/fat_per_100g, is_drink?}`, validated with the same bounds as creating a product in the tracker. A food key of an earlier estimate (`est:`) is not a product; the agent must write it as a new product."
- "The approval card (in-app chat card and MCP summary) lists every line as "label — amount unit · product name", marks new products "(ny produkt)", and ends with kcal per portion." (kcal per portion is added by ticket 05; this ticket leaves room for it.)
- "Accepting runs in one transaction: create each new product (shared, source custom, created by the user, as the tracker's create-product does), then the recipe and its lines; any failure rolls all of it back. A recipe image is still scheduled as now. No recipe-generation model call and no recipe-generation credit debit on this path."

- [ ] The chat "create recipe" action exists in both the in-app chat and the MCP adapter, with an executor (existing parity test pattern); the prompt-only "generate recipe" chat action is removed from both.
- [ ] Validation (spec "Seam 2"): a unit the product doesn't have is rejected (except `g`), an `est:` key is rejected with a message telling the agent to write a new product, nutrition outside the tracker's bounds is rejected, an empty line list is rejected. Next to each rejection, the matching valid input passes.
- [ ] The card text lists every line as "label — amount unit · product name" and marks new products "(ny produkt)" (asserted in a test).
- [ ] The tool description tells the agent to search for each product with Swedish everyday words, prefer the product the user named, write a new product (with its pack size) when none fits instead of substituting, and leave out anything the user says is at home.
- [ ] Accepting creates new products and the recipe with its lines in one transaction; the smoke proves it on the local test database, including that one invalid new product leaves no recipe, no lines and no products behind.
- [ ] New products are findable in the food search afterwards, as products created in the tracker are.
- [ ] No recipe-generation model call and no recipe-generation credit debit on this path; a recipe image is still scheduled.
- [ ] Dev tier green; the frontend type check passes.
