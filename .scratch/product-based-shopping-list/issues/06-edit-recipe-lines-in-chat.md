# 06: Edit recipe lines in chat

**What to build:** Andreas can tell the agent to fix a recipe without regenerating it: swap a line's product, change its amount or unit, change its wording, remove a line, or add a line (with a new product if needed). All changes for one recipe are shown on one approval card and applied together.

**Blocked by:** 04

**Status:** ready-for-agent

Spec rule, word for word: "A new "edit recipe lines" action takes a recipe and a list of operations — swap product, set amount/unit, set label, remove line, add line (same line shape as create, new products allowed) — shown on one card and applied in one transaction. Only product lines are edited by swap/set; remove works on any line."

- [ ] The chat "edit recipe lines" action exists in both the in-app chat and the MCP adapter, with an executor (existing parity test pattern).
- [ ] Validation: swap/set on a legacy line is rejected; remove on a legacy line is accepted; a unit the product doesn't have is rejected (except `g`); an `est:` key is rejected; a line id that isn't in the recipe is rejected. Next to each rejection, the matching valid input passes.
- [ ] The card lists each operation in plain words (e.g. "Byt produkt: riven ost → Riven ost tacomix (ny produkt)") and the recipe's new kcal per portion when it is all products (asserted in a test).
- [ ] Applying runs in one transaction including any new products; the smoke proves an edit lands on the shopping list and that a failing operation leaves the recipe unchanged and creates no products.
- [ ] The agent's recipe view gives each line an id the agent can use in this action.
- [ ] Dev tier green; the frontend type check passes.
