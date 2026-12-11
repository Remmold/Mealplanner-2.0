"""Throwaway local Postgres for Mealplanner end-to-end checks.

    uv run python -m scripts.testdb up      # fresh container, auth stand-in, every migration, seed
    uv run python -m scripts.testdb seed    # (re)seed the test user + household; idempotent
    uv run python -m scripts.testdb check   # app pool connects; seeded user reads its own household
    uv run python -m scripts.testdb upgrade-check  # like up, proving an old tick survives as fdc:<id>
    uv run python -m scripts.testdb down    # remove the container

Point the backend at it with an override on the command line, never by editing backend/.env:

    DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55434/postgres uv run python -m scripts.smoke_tracker <user_id>

Exits 1 on the first failure.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

CONTAINER = "mealplanner-testdb"
IMAGE = "postgres:17"
PORT = 55434
PASSWORD = "postgres"
DATABASE_URL = f"postgresql://postgres:{PASSWORD}@127.0.0.1:{PORT}/postgres"

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "supabase" / "migrations"

TEST_USER_ID = "00000000-0000-4000-8000-00000000e2e1"
TEST_USER_EMAIL = "smoke@mealplanner.test"
TEST_HOUSEHOLD_ID = "00000000-0000-4000-8000-00000000e2e2"
TEST_HOUSEHOLD_NAME = "Smoke test household"

# What the self-hosted auth server normally provides, cut to what the migrations
# and the app's RLS transactions use. Default privileges on public mirror the
# platform's grants; without them the authenticated role cannot read
# public.households even where RLS allows it.
AUTH_STAND_IN = """
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;

create schema auth;
grant usage on schema auth to anon, authenticated, service_role;

create table auth.users (
    id         uuid primary key,
    email      text unique,
    created_at timestamptz default now()
);

create function auth.uid() returns uuid
language sql stable
as $$
    select nullif(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid
$$;
grant execute on function auth.uid() to anon, authenticated, service_role;

grant usage on schema public to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables    to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
"""

SEED = f"""
insert into auth.users (id, email) values ('{TEST_USER_ID}', '{TEST_USER_EMAIL}')
    on conflict (id) do nothing;
insert into public.households (id, name) values ('{TEST_HOUSEHOLD_ID}', '{TEST_HOUSEHOLD_NAME}')
    on conflict (id) do nothing;
insert into public.household_members (household_id, user_id, role, locale)
    values ('{TEST_HOUSEHOLD_ID}', '{TEST_USER_ID}', 'owner', 'sv')
    on conflict (household_id, user_id) do nothing;
"""


class Fail(Exception):
    pass


def docker(*args: str, stdin: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(["docker", *args], input=stdin, capture_output=True)
    if check and proc.returncode != 0:
        raise Fail(f"docker {' '.join(args[:2])} failed:\n{proc.stderr.decode(errors='replace').strip()}")
    return proc


def psql(sql: bytes, label: str) -> None:
    proc = docker(
        "exec", "-i", CONTAINER,
        "psql", "-U", "postgres", "-d", "postgres", "-q",
        "-v", "ON_ERROR_STOP=1", "--single-transaction", "-f", "-",
        stdin=sql, check=False,
    )
    if proc.returncode != 0:
        raise Fail(f"{label} failed:\n{proc.stderr.decode(errors='replace').strip()}")


def migration_files() -> list[Path]:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"), key=lambda p: p.name)
    if not files:
        raise Fail(f"no migrations found in {MIGRATIONS_DIR}")
    return files


def wait_ready(timeout_s: float = 60) -> None:
    # The image's entrypoint runs a temporary server during init, so readiness
    # is only trusted once a real query succeeds over TCP.
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        proc = docker(
            "exec", CONTAINER, "psql", "-h", "127.0.0.1", "-U", "postgres",
            "-d", "postgres", "-tAc", "select 1", check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip() == b"1":
            return
        time.sleep(1)
    raise Fail(f"{CONTAINER} not ready after {timeout_s:.0f} s")


def down() -> None:
    docker("rm", "-f", "-v", CONTAINER, check=False)
    print(f"removed {CONTAINER} (if it existed)")


def seed() -> None:
    psql(SEED.encode(), "seed")
    print(f"seeded user {TEST_USER_ID} ({TEST_USER_EMAIL}) in household {TEST_HOUSEHOLD_ID}")


def start() -> None:
    down()
    docker(
        "run", "-d", "--name", CONTAINER,
        "-e", f"POSTGRES_PASSWORD={PASSWORD}",
        "-p", f"127.0.0.1:{PORT}:5432",
        IMAGE,
    )
    print(f"started {CONTAINER} ({IMAGE}) on 127.0.0.1:{PORT}")
    wait_ready()
    psql(AUTH_STAND_IN.encode(), "auth stand-in")


def apply(files: list[Path]) -> None:
    for f in files:
        psql(f.read_bytes(), f"migration {f.name}")
        print(f"  applied {f.name}")


def up() -> None:
    start()
    files = migration_files()
    apply(files)
    print(f"applied {len(files)} migrations")
    seed()
    print_usage()


TICK_KEY_MIGRATION = "20261212120000_shopping_checks_line_key.sql"
OLD_TICK_FDC_ID = 171077
OLD_TICK_RANGE = "2026-12-07_2026-12-13"


def query(sql: str) -> str:
    proc = docker("exec", CONTAINER, "psql", "-U", "postgres", "-d", "postgres", "-tAc", sql)
    return proc.stdout.decode().strip()


def upgrade_check() -> None:
    """Story 21: a tick saved before ticks were keyed by line survives the
    migration as the key fdc:<id>. Leaves a fully migrated, seeded database."""
    files = migration_files()
    names = [f.name for f in files]
    if TICK_KEY_MIGRATION not in names:
        raise Fail(f"{TICK_KEY_MIGRATION} not found")
    cut = names.index(TICK_KEY_MIGRATION)
    start()
    apply(files[:cut])
    seed()
    psql(
        f"insert into hearth.shopping_checks (household_id, range_key, fdc_id) "
        f"values ('{TEST_HOUSEHOLD_ID}', '{OLD_TICK_RANGE}', {OLD_TICK_FDC_ID});".encode(),
        "old-style tick",
    )
    print(f"  ticked fdc {OLD_TICK_FDC_ID} the old way")
    apply(files[cut:])
    keys = query(
        f"select line_key from hearth.shopping_checks "
        f"where household_id = '{TEST_HOUSEHOLD_ID}' and range_key = '{OLD_TICK_RANGE}'"
    )
    want = f"fdc:{OLD_TICK_FDC_ID}"
    print(("  ok    " if keys == want else "  FAIL  ") + f"the old tick is now keyed {keys!r}")
    if keys != want:
        raise Fail(f"old tick keyed {keys!r}, want {want!r}")
    print("upgrade-check passed")
    print_usage()


def print_usage() -> None:
    print()
    print(f"TEST_USER_ID={TEST_USER_ID}")
    print(f"DATABASE_URL={DATABASE_URL}")


def _is_test_db(url: str) -> bool:
    u = urlparse(url)
    return u.hostname in ("127.0.0.1", "localhost") and u.port == PORT


async def _check() -> None:
    url = os.environ.get("DATABASE_URL")
    if url is None:
        os.environ["DATABASE_URL"] = DATABASE_URL
    elif not _is_test_db(url):
        raise Fail(f"DATABASE_URL points somewhere other than the test database (port {PORT}); refusing")

    from api.auth import CurrentUser
    from api.db import close_pool, init_pool, service_tx, user_tx

    def ok(cond: bool, what: str) -> None:
        print(("  ok    " if cond else "  FAIL  ") + what)
        if not cond:
            raise Fail(what)

    await init_pool()
    try:
        async with service_tx() as conn:
            n = await conn.fetchval("select count(*) from public.households")
        ok(n is not None, f"app pool connects as service_role ({n} households)")

        user = CurrentUser(user_id=TEST_USER_ID, email=TEST_USER_EMAIL, raw_token="",
                           claims={"sub": TEST_USER_ID, "role": "authenticated"})
        async with user_tx(user) as conn:
            rows = await conn.fetch("select id::text, name from public.households")
            role = await conn.fetchval("select current_user")
        ok(role == "authenticated", f"user transaction runs as {role}")
        ok([r["id"] for r in rows] == [TEST_HOUSEHOLD_ID],
           f"seeded user reads exactly its own household ({[r['name'] for r in rows]})")

        stranger = CurrentUser(user_id="00000000-0000-4000-8000-0000000000ff", email=None, raw_token="",
                               claims={"sub": "00000000-0000-4000-8000-0000000000ff", "role": "authenticated"})
        async with user_tx(stranger) as conn:
            seen = await conn.fetchval("select count(*) from public.households")
        ok(seen == 0, f"a user with no household sees none ({seen}), so RLS is on")
    finally:
        await close_pool()


def check() -> None:
    asyncio.run(_check())
    print("check passed")


COMMANDS = {"up": up, "down": down, "seed": seed, "check": check, "upgrade-check": upgrade_check}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(2)
    try:
        COMMANDS[sys.argv[1]]()
    except Fail as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
