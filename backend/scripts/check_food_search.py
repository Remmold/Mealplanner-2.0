"""Search-quality check against the loaded food catalogue.

    uv run python -m scripts.check_food_search

Everyday Swedish words must surface the plain food near the top, the way a
person expects ("banan" -> Banan, not dried banana chips). Exits 1 on a miss.
"""

from __future__ import annotations

import asyncio
import re
import sys

from api.db import close_pool, init_pool, service_tx
from api.food_catalog import merge_hits, search_catalogue

# query -> (regex the top hit's name must match, how many top hits may be searched)
EXPECT: dict[str, tuple[str, int]] = {
    "banan": (r"^Banan$", 1),
    "ägg": (r"^Ägg", 1),
    "ägg kokt": (r"^Ägg, kokt", 1),
    "mjölk": (r"(mellan|standard|lätt|mini)mjölk|^Mjölk\b(?!pulver|dryck|choklad)", 3),
    "kaffe": (r"^Kaffe, bryggt", 1),
    "ris": (r"^Ris\b", 2),
    "ost": (r"ost", 3),
    "smör": (r"^Smör$", 1),
    "havregryn": (r"^Havregryn", 1),
    "knäcke": (r"^Knäckebröd", 1),
    "potatis": (r"^Potatis", 1),
    "äpple": (r"^Äpple", 1),
    "falukorv": (r"^Falukorv", 1),
    "kvarg": (r"^Kvarg", 1),
}


async def main() -> int:
    await init_pool()
    misses = 0
    try:
        async with service_tx() as conn:
            for q, (pattern, within) in EXPECT.items():
                hits = merge_hits([], await search_catalogue(conn, q, limit=30), set())
                names = [h.food.name for h in hits[:4]]
                ok = any(re.search(pattern, n, re.IGNORECASE) for n in names[:within])
                dupes = len(names) != len({n.lower() for n in names})
                misses += (not ok) + dupes
                flag = "ok  " if ok and not dupes else "MISS"
                print(f"  {flag}  {q:10} -> {' | '.join(names)}")
    finally:
        await close_pool()
    print("PASS" if not misses else f"FAIL ({misses})")
    return 1 if misses else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
