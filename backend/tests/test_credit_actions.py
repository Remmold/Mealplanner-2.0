import re
from pathlib import Path

from api.credits import ACTION_COST

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"


def _allowed_action_types() -> set[str]:
    """action_type values allowed by the newest migration that defines the check."""
    pattern = re.compile(r"action_type\s+in\s*\(([^)]*)\)", re.IGNORECASE)
    latest: set[str] | None = None
    for path in sorted(MIGRATIONS.glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        if "credit_ledger" not in sql:
            continue
        for match in pattern.finditer(sql):
            latest = set(re.findall(r"'([^']+)'", match.group(1)))
    assert latest is not None, "no credit_ledger action_type check found in migrations"
    return latest


def test_every_debited_action_is_allowed_by_the_ledger_constraint():
    missing = set(ACTION_COST) - _allowed_action_types()
    assert not missing, f"credit_ledger would reject debits for: {sorted(missing)}"
