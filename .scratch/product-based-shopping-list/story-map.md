# Story map: product-based shopping list

Each spec user story, the ticket criterion that delivers it, and the test that proves it (filled in by the ticket agent).

| Story | Ticket | Criterion | Proving test |
| --- | --- | --- | --- |
| 1 product per line | 04 | create recipe action with product lines | test_create_recipe_replaces_generate_recipe_in_both_adapters_with_an_executor; scripts/smoke_create_recipe.py (recipe has its three product lines) |
| 2 agent searches like food search | 04 | tool description: search with Swedish words, prefer named product | test_the_tool_tells_the_agent_how_to_pick_products |
| 3 create product when none fits | 04 | new-product line shape + accept creates it | test_an_earlier_estimate_is_not_a_product_and_must_be_written_as_a_new_one, test_nutrition_outside_the_trackers_bounds_is_rejected, test_a_new_product_without_a_pack_size_has_no_pack_unit; scripts/smoke_create_recipe.py (new product shared, source custom, created by the user) |
| 4 card lists every line | 04 | card text "label — amount unit · product name" | test_the_card_lists_every_line_with_its_product_and_marks_new_products; scripts/smoke_create_recipe.py |
| 5 "(ny produkt)" on card | 04 | card marks new products | test_the_card_lists_every_line_with_its_product_and_marks_new_products |
| 6 all or nothing | 04 | one transaction; invalid product leaves nothing | scripts/smoke_create_recipe.py (one invalid new product leaves no recipe, no lines, no products) |
| 7 own wording kept | 03 | label column; recipe API + agent view show label | test_agent_recipe_view_shows_product_lines_beside_legacy_lines; scripts/smoke_shopping.py (recipe API returns the product lines) |
| 8 amount in product unit | 03 | amount + unit columns; grams rule | test_amounts_scale_by_portions_over_servings, test_a_unit_the_product_no_longer_has_is_kept_with_its_label_and_amount, test_a_gram_line_still_counts_when_the_product_has_lost_every_other_unit; scripts/smoke_shopping.py |
| 9 two lines of one product kept | 03 | migration accepts; unit test sums | test_two_lines_of_one_product_in_one_recipe_are_summed; scripts/smoke_shopping.py (table takes two lines of one product) |
| 10 product display name on list | 03 | product lines show display name | test_his_three_dishes_make_his_weeks_list_in_whole_packs; scripts/smoke_shopping.py (product line names the product) |
| 11 sum grams × portions, whole packs | 03 | pack rounding + scaling tests | test_600_g_of_a_300_g_pack_is_two_whole_packs, test_amounts_scale_by_portions_over_servings, test_the_same_product_across_two_recipes_is_summed |
| 12 pieces when no pack | 03 | pieces test | test_a_product_without_a_pack_counts_whole_pieces |
| 13 grams rounded up to 10 g | 03 | grams test | test_a_product_with_neither_pack_nor_piece_counts_grams_rounded_up_to_10 |
| 14 always round up | 03 | 301 g → 2 förp test | test_amounts_always_round_up_to_whole_packs |
| 15 only identical products merged | 03 | two products never merged test | test_two_different_products_are_never_merged, test_his_three_dishes_make_his_weeks_list_in_whole_packs (béarnaise and kebabsås) |
| 16 product vs legacy never merged | 03 | product/legacy test | test_a_product_line_and_a_legacy_line_are_never_merged; scripts/smoke_shopping.py |
| 17 old recipes unchanged | 03 | legacy path unchanged; smoke legacy recipe | test_legacy_lines_keep_their_current_fields; scripts/smoke_shopping.py (legacy recipe + legacy lines beside product lines) |
| 18 extras unchanged | 02 | extras tick by own id, unchanged | extras code untouched; frontend type check |
| 19 always-buy unchanged | 02 | always-buy ticks as `fdc:<id>` | test_every_legacy_and_always_buy_line_is_keyed_by_its_usda_food, test_legacy_lines_keep_their_current_fields |
| 20 tick one line only | 02 | ticks by line key | test_a_tick_names_a_line_key; scripts/smoke_shopping.py |
| 21 existing ticks survive | 02 | migration converts to `fdc:<id>` | `scripts.testdb upgrade-check` (old-style tick inserted before 20261212120000, rest applied, asserts key `fdc:171077`) |
| 22 same ticks in app and agent | 02 | agent list marks by key | test_agent_list_marks_ticked_lines_by_key; scripts/smoke_shopping.py |
| 23 agent list shows products + packs | 03 | product lines via shared function the agent uses | test_agent_shopping_list_shows_product_names_with_packs_and_grams; scripts/smoke_shopping.py |
| 24 agent recipe view shows lines | 03 | agent recipe view criterion | test_agent_recipe_view_shows_product_lines_beside_legacy_lines; scripts/smoke_shopping.py |
| 25 edit lines in chat | 06 | edit recipe lines action | test_swap_or_set_on_a_legacy_line_is_rejected_but_remove_is_accepted, test_a_line_id_that_is_not_in_the_recipe_is_rejected, test_a_unit_the_product_does_not_have_is_rejected_except_grams, test_an_earlier_estimate_is_rejected, test_the_card_says_each_operation_in_plain_words_then_the_new_kcal_per_portion, test_the_edited_line_set_is_what_accepting_saves, test_edit_recipe_lines_is_in_both_adapters_with_an_executor, test_the_agent_recipe_view_gives_each_line_an_id; scripts/smoke_create_recipe.py (edit lands on the shopping list; a failing op and a mid-transaction product failure leave the recipe unchanged and no products) |
| 26 kcal from products | 05 | per-portion rule | test_an_all_product_recipe_has_kcal_and_macros_per_portion_from_its_products, test_one_legacy_line_makes_the_recipe_have_no_kcal_per_portion, test_a_unit_the_product_no_longer_has_makes_the_recipe_have_no_kcal_per_portion; scripts/smoke_create_recipe.py (recipe API kcal_per_portion 258), scripts/smoke_shopping.py (legacy lines: null) |
| 27 kcal shown in view + card | 05 | agent view + card criteria | test_the_card_ends_with_kcal_per_portion_counting_new_products_values; scripts/smoke_create_recipe.py (card ends with kcal per portion, agent recipe view shows it) |
| 28 new products findable | 04 | findable in food search | scripts/smoke_create_recipe.py (new product found by the food search) |
| 29 at-home items left out by agent | 04 | tool description: leave out at-home items | test_the_tool_tells_the_agent_how_to_pick_products |
| 30 every reader handles both kinds | 03 | recipe API, export, editor, cook mode, Shopping tab | scripts/smoke_shopping.py (list, recipe API, agent view, export); frontend type check (editor, cook mode, Shopping tab; screens by hand) |
