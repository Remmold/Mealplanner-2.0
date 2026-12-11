Done: built and green; pytest 155 passed, ruff clean on touched files, tsc ok, smoke_create_recipe + smoke_shopping passed on the test DB; committing, then self-review.
Next: self-review over fbca75e..HEAD.
Open reds: scripts/smoke_create_recipe.py first run crashed printing the edit card: `UnicodeEncodeError: 'charmap' codec can't encode character '→' in position 116: character maps to <undefined>` (cp1252 console; fixed: the smoke sets stdout to UTF-8). No pytest reds.
