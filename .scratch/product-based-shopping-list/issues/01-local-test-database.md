# 01: Local test database for Mealplanner

**What to build:** A developer (or a ticket agent) can start a throwaway local Postgres for Mealplanner with one command, get every repo migration applied to it, and point the backend at it, so the feature's end-to-end smoke (spec "Seam 3") can run without touching the live database. Today the local settings point at `127.0.0.1:5433`, which on this machine is another project's Postgres (the Continuum container), so nothing local can be trusted to hit a Mealplanner database.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] One script starts a throwaway `postgres:17` container on a port no other container uses (not 5432, 5433 or 55433, which are taken on this machine), and a second command removes it.
- [ ] Before the migrations it creates the minimum of what the self-hosted auth server normally provides: the `anon`, `authenticated` and `service_role` roles, an `auth` schema with a `users` table and an `auth.uid()` function. Only what the migrations need, nothing more.
- [ ] It applies every file in the repo's migrations folder in name order and fails loudly on the first error; all current migrations apply cleanly.
- [ ] It seeds one test user with a household (and membership) and prints the user id and the database URL to use.
- [ ] The backend runs against it through an environment override on the command line, never by editing `backend/.env` (that file points at the live setup and is not ours to change).
- [ ] A short check proves it: the app's database pool connects and a query as the seeded user reads its own household.
- [ ] Nothing in this ticket writes to the live database or to `backend/.env`.
