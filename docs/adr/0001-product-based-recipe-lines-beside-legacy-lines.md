# Product-based recipe lines live beside legacy USDA lines

Recipe lines now point at a product in the shared food list (with an amount in one of its units and the recipe's own wording), so the shopping list can name real store products and count whole packs. We added the product columns to the existing recipe-line table and made the USDA columns optional instead of migrating every recipe or adding a second table: old recipes, Explore imports and the week wizard keep producing USDA lines, and every reader handles both kinds. Only chat makes product-based recipes for now.

## Consequences

- Every reader of recipe lines (shopping list, recipe view, nutrition, export) must handle a line with a product and a line with a USDA food; don't "clean up" either branch until no writer produces legacy lines.
- A recipe may hold the same product on two lines; there is no one-line-per-food rule any more.
- The shopping list merges only identical products; a product line and a legacy line for "the same" food stay separate.
