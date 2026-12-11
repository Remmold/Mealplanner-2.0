# Progress: product-based shopping list

**Branch:** feature/product-based-shopping-list · **Base commit:** b667963 (every review diffs against this)
**Spec:** `.scratch/product-based-shopping-list/spec.md` · **Brief:** `brief.md` · **Story map:** `story-map.md`
**Flow:** stops 1–3 passed (grilling Q1–Q9 all accepted, spec ok, tickets ok on 2026-12-11). Now in step 4 (build every ticket, no stop), then the ship gate and retro per `C:\Users\remmold\.claude\skills\flow\SKILL.md`.

- 01 resolved: throwaway local test database (backend/scripts/testdb.py up/down/seed/check, port 55434) — bcbbdbc
- 02 resolved: shopping list lines carry a key and ticks are stored by line key (migration 20261212120000, smoke_shopping) — 74dcdcf
- 03 built: product lines on the shopping list (recipe_lines core, migration 20261213120000, recipe API/agent/export/frontend readers, smoke) — screens need a look — 2a6d220
- 04 resolved: create a recipe in chat from products (propose_create_recipe in both adapters, recipe.create_from_products executor in one transaction, Seam 2 checks in recipe_lines, generate-recipe chat action removed, smoke_create_recipe) — c657155
- 05 resolved: recipe kcal per portion from its products (recipe_lines.recipe_nutrition/proposed_nutrition, card ends with it, agent recipe view, recipe API kcal_per_portion; smoke_create_recipe extended) — 85072a0
- 06 resolved: edit recipe lines in chat (propose_edit_recipe_lines in both adapters, recipe.edit_lines executor in one transaction, recipe_lines.apply_edits, line ids in the agent's recipe view, smoke_create_recipe extended) — 621f678

## Follow-up: shopping list categories (reported by Andreas 2026-12-11, after ship)

His live list for 11–17 Dec puts 10 of 18 product lines under "Övrigt", and the rest under raw Livsmedelsverket group names ("Krydda", "Kryddning eller extrakt", "Grönsaksprodukter", "Färskost", "Rött kött") instead of store sections. Two causes, both in `backend/api/recipe_lines.py` (line ~118, `category = product.food_group or OTHER_CATEGORY`):
1. Products created in chat (`recipe_tools._create_product` → `store_food`) never get a food group, so they all fall to "Övrigt".
2. Product lines use the raw SLV food group, while legacy lines go through `api.ingredients.map_food_group` (USDA groups → store sections), so the two kinds sort into different, inconsistent sections.
Open decision for Andreas: one store-section list for both kinds (which sections, Swedish names), a mapping from SLV food groups to it, and the agent picking a section for each new product (a fixed list in the tool schema). Then backfill the 10 products he has (tomater, kålmix, lövbiff, béarnaise, kebabsås, gräddfil, nachochips, riven ost, tacosås, tortillabröd).
- 2026-12-11 decided (Andreas approved): 19 store sections in walking order with sv/en labels, mapping from every SLV group, the curated categories and USDA groups (`backend/api/store_sections.py`; fresh herbs/garlic → produce, "fryst" → frozen by name). Chat new products must pick a section (enum in the tool schema), saved in new nullable `hearth.foods.shop_section` (migration 20261215120000). Built in f3c427f. Ship tier green: pytest 172, ruff clean on touched files, tsc + vite build, fresh testdb: check, upgrade-check, smoke_shopping, smoke_create_recipe.
- To ship (needs Andreas's go): apply 20261215120000 on live, push to main (deploy), then run `.scratch/product-based-shopping-list/backfill-shop-sections.sql` on live (products on recipes planned 11-17 Dec; dry-run on testdb ok). Lane 2: `C:\projects\test-flows\Mealplanner-2.0\shopping-list-sections.md`.

## Conductor notes (pass to the next ticket prompts)

- Review base for ticket 05: 940deb5 (then each ticket's last commit).
- Agents append their progress line at the end of the file; move it up into the list above.

## For the ship gate

- Migration 20261212120000 keeps `fdc_id` (nullable) + a unique index on (household_id, range_key, fdc_id) + an insert trigger so the OLD backend keeps ticking between applying the migration on live and the new backend starting. Known gaps: a rollback to the old backend after `food:` ticks exist breaks old GET /checks (null fdc_id); a browser tab open across the deploy can't tick until reload. A later migration can drop the shim column/index/trigger.
- Apply every new migration on live before the new backend starts; deploy = push to main and needs Andreas's go.
- Then run `smoke_shopping.py` once inside the live backend, and recreate his 3 dishes (design doc step 6).
- Whole-branch review must look at: ticket 04's `_create_product` switching to `service_role` inside the user's transaction and back to `authenticated` (claims kept?); an old pending `recipe.create` card on live returns "Unknown action kind" and is marked accepted.
- Lane 2 (from 03): a product-line recipe on the calendar → Plan tab shopping panel (name, packs, "(N g)", tick one), hidden recipe editor (view/edit/save keeps product lines), cook mode, hidden Shopping tab. From 04: a create-recipe card in the in-app chat shows its lines on separate lines.
- Choices 03 made where the spec was silent: an unresolvable line shows as a note on its product's shopping line (`+ 2 påse; <label>`), or alone with 0 g; the hidden editor's save deletes only legacy lines.
- Rollback hazard: once product lines exist, the old backend's recipe readers call float() on NULL grams, so /recipes and get_recipe 500 for that household — rolling back the backend means deleting product lines first.
- New migrations to apply on live with the rest: 20261214120000 (tick key at most 10 digits) and 20261214120100 (pending card status `executing`, claimed on accept).
- Ship-gate review fixes (items 1-7): 50d4e43
- Ship tier green on e5bacd6 (2026-12-11): pytest 160 passed, ruff clean on all branch .py files, tsc + vite build ok, fresh testdb: upgrade-check, smoke_shopping, smoke_create_recipe, check all passed.
- Lane 2: `C:\projects\test-flows\Mealplanner-2.0\product-based-shopping-list.md` (run 2026-12-11-A, on live after deploy).
- 2026-12-11 shipped: the 4 migrations applied on live (backup `/root/mp-backups/apps-pre-product-lines-20261211.dump` on hostup), main fast-forwarded to cc46194 and deployed (run 48771954887: test, build, deploy all green). Retro 1 (CI test job) and 3 (brief) kept and committed in cc46194.
- Live smoke_shopping (scripts tar'd into the container, not in the image) passed every step up to the account export, then red: `asyncpg.exceptions.UndefinedColumnError: column h.updated_at does not exist`. Live `public.households` lacks `updated_at` (the only column drift against a migration-built DB; lost in the 11-29 appstack move), so "export my data" is broken on live, not caused by this branch. No smoke leftovers on live. With Andreas's go the column was added on live; smoke_shopping then passed on live with no leftovers. Remaining: his Lane 2 run (test-flow product-based-shopping-list.md) and recreating his 3 dishes, which that run does.
- 2026-12-11 shipped store sections: backup `/root/mp-backups/apps-pre-shop-section-20261211.dump` on hostup, 20261215120000 applied on live, main fast-forwarded to 14f5e6a and deployed (run 48780087961: test, build, deploy green), backfill set sections on all 10 products (none unmatched). The live 11-17 Dec list via the agent: 18 product lines in 9 sections, walking order, nothing in Övrigt. Remaining: Andreas's Lane 2 run (shopping-list-sections.md).
