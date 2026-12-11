# Ticket brief: product-based shopping list

Every ticket agent follows every rule here. The ticket prompt gives the ticket path, the review base and what earlier tickets taught.

- **Repo:** `C:\projects\personal\Mealplanner-2.0`, branch `feature/product-based-shopping-list`. Work in the main checkout (no worktree).
- **How:** read and follow `C:\Users\remmold\.claude\plugins\cache\mattpocock\mattpocock-skills\1.3.2\skills\engineering\implement\SKILL.md`; use the Skill tool for `mattpocock-skills:tdd` as it says.
- **Agreed:** the seams and decisions are in `.scratch/product-based-shopping-list/spec.md`, `GLOSSARY.md` and `docs/adr/0001-product-based-recipe-lines-beside-legacy-lines.md`; don't ask about them. Use the glossary's words. If you need a decision the spec and ticket don't settle, stop and report the question; don't guess.
- **Repo rules:** `CLAUDE.md` (local, gitignored) and `docs/agents/*.md`. Background facts: `.design/product-based-shopping-list.md`.
- **Dev tier (per round, one test run at a time):**
  1. `cd backend && uv run pytest -q` (baseline 108 passed)
  2. `cd backend && uv run ruff check <the .py files you touched>` (ruff has 12 pre-existing errors elsewhere; your touched files must be clean)
  3. `cd frontend && npx tsc --noEmit -p .` when any frontend file changed (the frontend uses npm's lockfile; don't run pnpm in it, don't install anything)
  Rerun it after any edit, even a comment. If you change something every screen shows (the app shell, the Plan tab layout), also run the frontend production build once: `cd frontend && npx vite build`.
- **Database:** never connect to the live database and never edit `backend/.env` (its `127.0.0.1:5433` is another project's Postgres on this machine). End-to-end checks run against the throwaway local database from ticket 01, via an environment override on the command line.
- **Commit** to the branch as soon as it is green, before the code review; review fixes go in a follow-up commit. Commit only the files you name, `git commit -- <paths>` (use `git add` first for new files). Never push, never post anything anywhere. Never `git stash`, checkout or reset: other sessions share the working tree. Never commit `.env*` files or the untracked `backend/_*.py` scripts.
- **Code review:** do it yourself in your own run over `git diff <review base>..HEAD` against the repo rules, the ticket and the spec. Don't invoke the `code-review` skill and never launch background review agents.
- **Edits:** with the Edit/Write tools; a scripted rewrite writes to a temp file and renames it only after the write succeeds.
- **Tests:** a test this flow added that fails even once is a bug in this ticket: make it wait on its condition, never "rerun if flaky". The moment any run goes red, write its test name and FAIL lines verbatim into your progress file, even when a retry passes. A test fake that mirrors a server rule imports that rule from the shared code instead of copying it.
- **Progress file:** after each round, overwrite `<ticket path minus .md>.progress.md` with 3 lines (done, next step, open reds). If you are low on room after the commit, don't start the review: set the status `in-progress — built, review pending`, say so in the progress file, and report.
- **Ticket status:** `**Status:** in-progress` before your first edit; `**Status:** resolved` after your commit; `**Status:** blocked — <why>` if stuck; `built` when a criterion needs a person at a running app (say which). Only the words in `docs/agents/issue-tracker.md`'s lifecycle table. Tick (`- [x]`) each criterion you met before setting the closed word; one you could not see running stays unticked with a note. Fill your test names into `story-map.md`'s "Proving test" column for your ticket's stories.
- **Commit with the code:** the ticket file, its progress file, `story-map.md`, and one line appended to `progress.md`: `- NN resolved: <what> — <commit>`. Nothing of yours stays uncommitted when you report.
- **Lane 2:** never write a test-flow file; list any by-hand steps in your report.
- **Waits:** no single tool call waits longer than 4 minutes; long runs go in the background with bounded checks at least every 4 minutes.
- **Report** in ≤10 lines: done or blocked, commit hash, tests run and their result (a red by name with its FAIL lines, never just a count), anything the next ticket should know.
