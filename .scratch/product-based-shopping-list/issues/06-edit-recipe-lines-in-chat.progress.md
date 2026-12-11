Done: committed 621f678; self-review over fbca75e..HEAD found nothing to fix; pytest 155 passed, ruff clean on touched files, tsc ok, smoke_create_recipe + smoke_shopping passed on the test DB.
Next: none (resolved); by hand: an in-app edit-recipe-lines card shows one plain-words line per edit and the kcal line.
Open reds: scripts/smoke_create_recipe.py first run crashed printing the edit card: `UnicodeEncodeError: 'charmap' codec can't encode character '\u2192' in position 116: character maps to <undefined>` (cp1252 console; fixed: the smoke sets stdout to UTF-8). No pytest reds.
