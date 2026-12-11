# 05: Recipe kcal per portion from its products

**What to build:** A product-based recipe knows its kcal (and protein, carbs, fat) per portion from the same products the tracker logs, and shows it in the agent's recipe view, on the create-recipe card and in the recipe API.

**Blocked by:** 04

**Status:** resolved

Spec rule, word for word: "kcal (and protein/carbs/fat) per portion of a recipe whose lines are all product lines = Σ line grams × product per-100 g ÷ 100 ÷ servings. Recipe API output gains `kcal_per_portion` (null when any line is legacy or unresolvable). The hidden recipe editor's USDA total is unchanged."

- [x] The shared recipe-line core computes kcal, protein, carbs and fat per portion by the rule above; unit tests cover an all-product recipe, a recipe with one legacy line (null), and one with an unresolvable unit (null).
- [x] The recipe API returns `kcal_per_portion` by the rule above.
- [x] The agent's recipe view shows kcal per portion for an all-product recipe.
- [x] The create-recipe card ends with kcal per portion, computed from the proposed lines including new products' values (asserted in a test).
- [x] The hidden recipe editor's USDA total is unchanged. (No editor or nutrition-endpoint code touched; the frontend only gains an optional `kcal_per_portion` on the recipe type.)
- [x] Dev tier green; the frontend type check passes.
