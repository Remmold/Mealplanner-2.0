# 02: Ticks keyed by the shopping list line

**What to build:** Every shopping list line carries a key, and a tick is stored against that key instead of a USDA food id, so that later two different products never share a tick. With only legacy lines existing yet, every key is `fdc:<id>`; the Plan tab's shopping panel and the agent's shopping list behave exactly as today, and ticks Andreas already made survive.

**Blocked by:** 01

**Status:** ready-for-agent

Spec, word for word: "Every shopping list line carries a key: `food:<id>` for products, `fdc:<id>` for legacy and always-buy lines. The ticks table gets a text key column replacing the USDA id in its primary key; existing ticks are converted to `fdc:<id>` in the migration. The tick endpoint, the agent's shopping list and the Plan tab's shopping panel use the key. The response keeps its current fields, plus `key` and `food_id` (nullable); legacy lines keep `fdc_id`."

- [ ] A new migration adds the text key column to the ticks table, fills it with `fdc:<id>` for every existing row, and makes (household, range key, line key) the primary key. Applied on the local test database from 01 with a pre-existing tick row, the row survives as `fdc:<id>`.
- [ ] Every shopping list line in the response has `key` (`fdc:<id>` for legacy and always-buy lines) and `food_id` (null for now); all current fields are unchanged.
- [ ] The tick endpoint reads and writes ticks by line key.
- [ ] The Plan tab's shopping panel ticks by `key`; extras keep ticking by their own id, unchanged.
- [ ] The agent's shopping list marks ticked lines by key, so a tick made in the app shows in the agent's list and the other way round.
- [ ] Always-buy items tick exactly as before (key `fdc:<id>`).
- [ ] A smoke script for this feature (spec "Seam 3") exists and, against the local test database from 01: puts a legacy recipe on the calendar on a far-past date range, reads the list through the same function the app and agent use, ticks a line by key, reads it back ticked, and deletes everything it created.
- [ ] Dev tier green; the frontend type check passes.
