Done: testdb.py up/down/seed/check; 24 migrations apply; check passes (pool connects, seeded user reads own household, RLS hides it from a stranger); pytest 108 passed; ruff clean.
Next: none; container left running for later tickets (`uv run python -m scripts.testdb up` recreates it).
Open reds: none.
