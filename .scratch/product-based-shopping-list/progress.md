# Progress: product-based shopping list

**Branch:** feature/product-based-shopping-list · **Base commit:** b667963 (every review diffs against this)
**Spec:** `.scratch/product-based-shopping-list/spec.md` · **Brief:** `brief.md` · **Story map:** `story-map.md`
**Flow:** stops 1–3 passed (grilling Q1–Q9 all accepted, spec ok, tickets ok on 2026-12-11). Now in step 4 (build every ticket, no stop), then the ship gate and retro per `C:\Users\remmold\.claude\skills\flow\SKILL.md`.

- 01 resolved: throwaway local test database (backend/scripts/testdb.py up/down/seed/check, port 55434) — bcbbdbc
- 02 resolved: shopping list lines carry a key and ticks are stored by line key (migration 20261212120000, smoke_shopping) — 74dcdcf
- 03 built: product lines on the shopping list (recipe_lines core, migration 20261213120000, recipe API/agent/export/frontend readers, smoke) — screens need a look — 2a6d220

## Conductor notes (pass to the next ticket prompts)

- For 03: product lines only need `key=f"food:{id}"` and `food_id`; ticking already accepts `food:` keys. Legacy item building is the plain function `legacy_items(...)`, with `legacy_line_key()` and `checked_keys(conn, range_key)` beside it in `backend/api/shopping.py`. Extend `backend/scripts/smoke_shopping.py` for Seam 3 rather than starting a new script (it adds a temporary USDA row on an empty DB and cleans up).
- Review base for ticket 03: 1f1d821 (then each ticket's last commit).

## For the ship gate

- Migration 20261212120000 keeps `fdc_id` (nullable) + a unique index on (household_id, range_key, fdc_id) + an insert trigger so the OLD backend keeps ticking between applying the migration on live and the new backend starting. Known gaps: a rollback to the old backend after `food:` ticks exist breaks old GET /checks (null fdc_id); a browser tab open across the deploy can't tick until reload. A later migration can drop the shim column/index/trigger.
- Apply every new migration on live before the new backend starts; deploy = push to main and needs Andreas's go.
- Then run `smoke_shopping.py` once inside the live backend, and recreate his 3 dishes (design doc step 6).
- 04 resolved: create a recipe in chat from products (propose_create_recipe in both adapters, recipe.create_from_products executor in one transaction, Seam 2 checks in recipe_lines, generate-recipe chat action removed, smoke_create_recipe) — c657155
