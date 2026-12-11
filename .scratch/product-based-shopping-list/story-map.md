# Story map: product-based shopping list

Each spec user story, the ticket criterion that delivers it, and the test that proves it (filled in by the ticket agent).

| Story | Ticket | Criterion | Proving test |
| --- | --- | --- | --- |
| 1 product per line | 04 | create recipe action with product lines | |
| 2 agent searches like food search | 04 | tool description: search with Swedish words, prefer named product | |
| 3 create product when none fits | 04 | new-product line shape + accept creates it | |
| 4 card lists every line | 04 | card text "label — amount unit · product name" | |
| 5 "(ny produkt)" on card | 04 | card marks new products | |
| 6 all or nothing | 04 | one transaction; invalid product leaves nothing | |
| 7 own wording kept | 03 | label column; recipe API + agent view show label | |
| 8 amount in product unit | 03 | amount + unit columns; grams rule | |
| 9 two lines of one product kept | 03 | migration accepts; unit test sums | |
| 10 product display name on list | 03 | product lines show display name | |
| 11 sum grams × portions, whole packs | 03 | pack rounding + scaling tests | |
| 12 pieces when no pack | 03 | pieces test | |
| 13 grams rounded up to 10 g | 03 | grams test | |
| 14 always round up | 03 | 301 g → 2 förp test | |
| 15 only identical products merged | 03 | two products never merged test | |
| 16 product vs legacy never merged | 03 | product/legacy test | |
| 17 old recipes unchanged | 03 | legacy path unchanged; smoke legacy recipe | |
| 18 extras unchanged | 02 | extras tick by own id, unchanged | extras code untouched; frontend type check |
| 19 always-buy unchanged | 02 | always-buy ticks as `fdc:<id>` | test_every_legacy_and_always_buy_line_is_keyed_by_its_usda_food, test_legacy_lines_keep_their_current_fields |
| 20 tick one line only | 02 | ticks by line key | test_a_tick_names_a_line_key; scripts/smoke_shopping.py |
| 21 existing ticks survive | 02 | migration converts to `fdc:<id>` | one-off migration run on the test database (pre-existing tick became fdc:171077) |
| 22 same ticks in app and agent | 02 | agent list marks by key | test_agent_list_marks_ticked_lines_by_key; scripts/smoke_shopping.py |
| 23 agent list shows products + packs | 03 | product lines via shared function the agent uses | |
| 24 agent recipe view shows lines | 03 | agent recipe view criterion | |
| 25 edit lines in chat | 06 | edit recipe lines action | |
| 26 kcal from products | 05 | per-portion rule | |
| 27 kcal shown in view + card | 05 | agent view + card criteria | |
| 28 new products findable | 04 | findable in food search | |
| 29 at-home items left out by agent | 04 | tool description: leave out at-home items | |
| 30 every reader handles both kinds | 03 | recipe API, export, editor, cook mode, Shopping tab | |
