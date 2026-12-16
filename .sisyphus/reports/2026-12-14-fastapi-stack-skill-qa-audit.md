# QA Audit Report: FastAPI stack skill (pilot)

**Date:** 2026-12-14
**Auditor:** Reviewer
**Scope:** `git diff origin/main..HEAD` on `claude/specialized-agents-exploration-ca5f56`.
HEAD_SHA `efeaf75aae47e3cbd2b20628c7d8cfe692d23a5e`, BASE_SHA (= merge-base = origin/main)
`031b6be0e169e7dfea998cae7e2ca1e9e67fb678`. 5 commits, 14 files. All reads at these two SHAs via
`git show` / `git archive`; uncommitted working-tree changes ignored.
**Plan:** `.sisyphus/plans/fastapi-stack-skill.md`; fact source: "Research ledger" in
`.sisyphus/discovery/fastapi-stack-skill.md`.
**Severity Summary:** 0 Critical | 1 Major | 3 Minor | 7 Info

## Executive Summary

No embedded instructions, prompt injection, hidden characters, odd URLs or query strings in
`skills/python-fastapi/SKILL.md`. The wiring is correct and consistent: same path, same
precedence wording in the template, all three builder tiers and test-writer, rendered tiers are
not stale, no allowlist changes, no pinned lifecycle section touched. The test suite shows the
same failures as origin/main and no new ones. The suspected Testing-section flaw is real. The
skill tells async tests that need lifespan to "use the `TestClient` with-block". That advice is
not in the ledger, and a scratch probe shows it splits lifespan and requests across two event
loops, so a lifespan-created loop-bound resource times out. Rated MAJOR. The other findings are
smaller accuracy and maintainability points.

## Findings

### [MAJOR] Async-test lifespan advice is unsourced and wrong

**Category:** Bug (content accuracy)
**File(s):** `skills/python-fastapi/SKILL.md:207`
**Confidence:** [VERIFIED]
**Status:** Confirmed (caller-suspected)

**Description:**
The "Async tests" row ends with a fix that the Research ledger does not contain. The ledger
(discovery brief line 185) says only "AsyncClient does not run lifespan." The skill adds a
remedy: enter `TestClient` inside the async test. `TestClient` runs the app (and its lifespan)
on its own event loop in a portal thread. `AsyncClient`/`ASGITransport` runs requests on the
test's loop. Anything loop-bound that lifespan creates (an async engine, a connection pool, a
queue with a worker task) is then used from the wrong loop. The FastAPI async-tests page the row
cites also says the TestClient can't be used inside async test functions. I'm citing that page
from memory because it isn't in the ledger. The probe below does not depend on it.

**Evidence:**
- HEAD `skills/python-fastapi/SKILL.md:207`:
  `| Async tests | ... **\`AsyncClient\` does not run lifespan**; use the \`TestClient\` with-block when a test needs lifespan. ...| FastAPI docs, async tests page |`
- Ledger (`.sisyphus/discovery/fastapi-stack-skill.md:185`): `AsyncClient does not run lifespan. AsyncClient(app=...) removed in httpx 0.28.0.` No remedy is stated.
- Scratch probe (fastapi 0.168.1, starlette 1.10.0, httpx 0.29.0, anyio backend asyncio):
  - A route reporting `request.app.state.loop is asyncio.get_running_loop()` returned
    `{'same_loop': False}` under `with TestClient(app):` + `AsyncClient(transport=ASGITransport(app=app))`.
  - Lifespan creates `asyncio.Queue()` plus a worker task. The route enqueues and awaits a reply.
    A sync `with TestClient(app) as client:` test passed. The same route under the skill's async
    advice failed with `TimeoutError` (1 failed, 1 passed).

**Impact:**
`test-writer` and the builders now read this skill. Following the row produces async tests that
pass trivially, or that hang or fail with cross-loop errors once lifespan owns a real async
resource. This is the only content that breaks the plan's acceptance rule "no unsourced claims"
(plan Task 2). It sits on one of the three eval trap themes (async test client setup).

**Reproduction Steps:**
1. App with `lifespan` that creates an `asyncio.Queue` and starts a worker task. A route puts
   `(n, future)` on it and awaits the future.
2. `@pytest.mark.anyio async def test(): with TestClient(app): async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac: await ac.get(...)`
3. Expected (per skill): lifespan available, request succeeds. Actual: `TimeoutError`. The same
   route passes in a sync `with TestClient(app)` test.

**Recommended Fix:**
Replace the clause with something the ledger supports: "If a test needs lifespan, write it as a
sync test with `with TestClient(app) as client:`. Do not enter `TestClient` inside an async
test." If an async-with-lifespan recipe is wanted (for example `asgi-lifespan`'s
`LifespanManager`, which the FastAPI page names), verify it against the primary source and add it
to the ledger first. Otherwise omit it and point to the FastAPI async-tests page.

---

### [MINOR] Pydantic table labels every v1 row as "breaks on v2"

**Category:** Bug (content accuracy)
**File(s):** `skills/python-fastapi/SKILL.md:70`, `:61`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The header `| v1 (breaks on v2) | v2 |` and the section intro "These break or misbehave at the
version shown" treat three different things as one: hard errors, silent behaviour changes, and
deprecation warnings. The ledger gives only the mapping. It does not claim anything breaks.
At pydantic 2.14.4 most rows still work with a deprecation warning. Two raise an error. One,
`orm_mode`, is silently ignored. That last one is the dangerous case, and the table does not
single it out.

**Evidence:**
- HEAD `SKILL.md:70`: `| v1 (breaks on v2) | v2 |`
- Probe at pydantic 2.14.4: `.dict()`, `.json()`, `parse_obj`, `.copy()`, `@validator`, `class Config`
  all work and emit `PydanticDeprecatedSince20`. `regex=` raises `PydanticUserError`.
  `from pydantic import BaseSettings` raises `PydanticImportError`. `orm_mode = True` gives
  `UserWarning ... 'orm_mode' has been renamed to 'from_attributes'`, but
  `M.model_config.get("from_attributes")` is `None`. The setting is not applied.

**Impact:**
A reader may treat working deprecated calls as defects, which pushes against precedence rule 3.
Or the reader may miss that `orm_mode` silently stops working. The eval found the skill's value
lies in silent traps, so this distinction matters.

**Reproduction Steps:**
1. Install pydantic 2.14.x. Define a model with `class Config: orm_mode = True`, `@validator`, and call `.dict()`.
2. Expected (per header): breaks. Actual: works with deprecation warnings, except `orm_mode`, which is silently not applied.

**Recommended Fix:**
Relabel the column "v1 (deprecated or removed in v2)". Mark the rows that raise (`regex=`,
`BaseSettings`, and `__root__` if verified) and the row that silently stops applying
(`orm_mode`). The marks need ledger support, from a fresh verification pass or the probe above.

---

### [MINOR] The gate says "stop here", then carves out non-FastAPI projects

**Category:** Maintainability (instruction consistency)
**File(s):** `skills/python-fastapi/SKILL.md:17-19`, `:3`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The gate says `No signal, no skill: stop here.` The next sentence says a Pydantic-only or
SQLAlchemy-only project is in scope "for the rows of the traps tables that name those
packages". The frontmatter says "Applies only to a project that actually uses FastAPI". The plan
says "otherwise does not apply". The orchestrator names the skill only "whose gate matches", so
it never reaches such projects through the brief. It can still reach them through description
triggers ("Pydantic v2", "async SQLAlchemy") in a plain session.

**Evidence:**
- HEAD `SKILL.md:17-19`: `No signal, no skill: stop here. A Pydantic-only or SQLAlchemy-only project is out
of scope except for the rows of the traps tables that name those packages and
that the project actually imports.`
- HEAD `SKILL.md:3`: `... Applies only to a project that actually uses FastAPI. ...`

**Impact:**
A reader can't tell whether the gate is binary. The two routes into the skill (orchestrator vs
description trigger) handle the same project differently.

**Reproduction Steps:**
1. In a plain session on a SQLAlchemy-only repo, say "async SQLAlchemy" (a description trigger).
2. The skill loads. The frontmatter says it doesn't apply, but line 18 applies the SQLAlchemy rows.

**Recommended Fix:**
Pick one. Either make the gate binary and delete the carve-out, or keep it and say so in the
frontmatter and plan.

---

### [MINOR] "Stack skill" is undefined, so the orchestrator cannot find them deterministically

**Category:** Maintainability (wiring)
**File(s):** `agents/orchestrator.md:139-142` (HEAD)
**Confidence:** [INFERRED]
**Status:** New

**Description:**
The orchestrator is told to list "only skills present at `~/.claude/skills/<name>/SKILL.md` …
whose gate matches the detected stack". Nothing marks a skill as a stack skill: no frontmatter
key, naming convention or registry. To follow the rule, the orchestrator has to judge every
installed skill (37 here, more in a user's brain) from its description, or open each one to find
a gate. With one stack skill this works. The plan's stated goal is "future stack skills need no
tier edits" (brief line 46-47), and that goal is only met on the builder side.

**Evidence:**
- HEAD `agents/orchestrator.md`: `**Stack skills** lists only skills present at \`~/.claude/skills/<name>/SKILL.md\`
(never the project's own \`skills/\` directory — in a user's project that is their
folder) whose gate matches the detected stack.`
- `layered-api-design` also opens with "The gate" (brief line 10-12) but is declaration-gated,
  not a stack skill. A "has a gate" heuristic would wrongly include it.

**Impact:**
Detection is a judgement call, not a lookup. It can name the wrong skill or miss one as the set
grows. The consequence is inferred: there is nothing to quote about future behaviour.

**Recommended Fix:**
Add a cheap discriminator. One option is a "Detection signals" section the orchestrator
explicitly matches against (only stack skills carry one). Another is a documented naming
convention (`<lang>-<framework>`). If a frontmatter key is preferred, check
`tests/test_frontmatter_yaml.py` first. Pin whichever you choose in `tests/test_stack_skills.py`.

---

### [INFO] The verified table was already out of date a month later, and rule 4 then drops whole packages

**Category:** Maintainability
**File(s):** `skills/python-fastapi/SKILL.md:32-34`, `:43`, `:49`; `ROADMAP.md` (re-verify due 2027-02)
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
On 2026-12-14, `pip install fastapi httpx` resolved to fastapi 0.168.1 and httpx 0.29.0. The
table lists 0.162.5 and 0.28.1. Under rule 4 (`If a pin is newer than the table below, this
skill has no authority over that package`), any new project now gets no FastAPI or httpx
guidance. That includes the 0.160 and 0.162 traps, which still hold for newer pins. The
2027-02 re-verify date is slow for a 0.x package that ships minors monthly.

**Recommended Fix:**
This is a plan decision, so here are options rather than a prescription. Narrow rule 4 to "rows
whose boundary is at or below your pin still apply; behaviour after the verified version is
unknown". Or shorten the re-verify cadence.

---

### [INFO] SQLModel pin claim stretched past the ledger

**Category:** Bug (content accuracy, minor)
**File(s):** `skills/python-fastapi/SKILL.md:168`, `:48`
**Confidence:** [VERIFIED]
**Status:** New

The ledger says `0.0.48 (2026-10-06) added SQLAlchemy 2.1 support; pins SQLAlchemy >=2.0.14,<2.2.`
Line 168 says `(\`>=2.0.14,<2.2\` as of 0.0.48/0.0.49)`. Nothing in the ledger covers 0.0.49's
pin. Either verify it or drop "/0.0.49".

---

### [INFO] SQLModel fixture snippet goes against the skill's own teardown advice

**Category:** Maintainability
**File(s):** `skills/python-fastapi/SKILL.md:178-181`, `:208`
**Confidence:** [VERIFIED]
**Status:** New

The snippet calls `app.dependency_overrides.clear()` after the `with Session(engine)` block,
with no `try/finally` or fixture teardown. Line 208 says "Clear afterwards … in a fixture's
teardown." A failing test leaks the override into later tests. Show it as a `yield` fixture with
the clear in teardown, which matches the SQLModel tutorial the row cites.

---

### [INFO] pytest-asyncio strict-mode row puts the change at the wrong version

**Category:** Bug (content accuracy, minor)
**File(s):** `skills/python-fastapi/SKILL.md:145`
**Confidence:** [INFERRED]
**Status:** New

`| pytest-asyncio >=1.0 | Strict mode is the default. |`: strict became the default well before
1.0 (0.19, from memory, not in the ledger). The statement is true for pins >=1.0, so the effect
is limited to misdating the change. The ledger groups it under the 1.x bullet, so the ledger is
the root of this.

---

### [INFO] Orchestrator charter hard-codes a FastAPI version fact

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:98` (HEAD)
**Confidence:** [VERIFIED]
**Status:** New

`packages (FastAPI's breaking changes land at 0.160 and 0.162)`: a framework-specific,
time-bound fact inside the generic orchestrator, which goes stale with the skill and is outside
the ROADMAP re-verify item. Consider a generic example ("e.g. a 0.x minor bump") or a pointer
to the skill.

---

### [INFO] Weak spots in `tests/test_stack_skills.py`

**Category:** Maintainability (test quality)
**File(s):** `tests/test_stack_skills.py:297-308`, `:376-388`
**Confidence:** [VERIFIED]
**Status:** New

Overall the tests are meaningful, not tautological. They check tier parity, that the pointer
sits inside step 1, the field inside `<result>`, the structure of the template's Stack section,
the Trivial-path rule, the user-dir-only rule, and the skill's frontmatter, sections and date
format. They key on stable anchors, as their docstring says. Two loose assertions:
- `test_the_digest_carries_the_stack_section`: `any("Stack" in p for p in digest_rules)` passes
  for any paragraph that contains `**digest**` and the substring "Stack", even one that says the
  digest omits it.
- `test_precedence_puts_existing_code_before_the_lockfile` compares the first occurrences of
  "existing code" and "lockfile". An intro sentence that mentions existing code would mask a
  reordering. It also never checks that the skill ranks itself below the lockfile.
Neither needs fixing for the pilot.

---

### [INFO] Pointer paragraph is one unwrapped ~420-character line

**Category:** Maintainability (style)
**File(s):** `agents/_src/tiers.md.tmpl` (and rendered tiers, e.g. `agents/builder.md:82`), `agents/test-writer.md:49`
**Confidence:** [VERIFIED]
**Status:** New

The surrounding prose is hard-wrapped at about 80 columns. The new paragraph is one line. This
has no functional effect, and the tests collapse whitespace. A concurrent formatting fix may
already cover it.

---

## Focus-area results

**1. Prompt injection / embedded instructions: clean [VERIFIED].**
I scanned all 229 lines at HEAD:
- The only non-ASCII characters are 8 em dashes. There are no zero-width or bidi characters and
  no CR characters.
- There are no `http(s)://` URLs except the test `base_url="http://test"`.
- There are no query strings, `utm_` parameters, HTML comments or tags.
- Every domain is a primary source: fastapi.tiangolo.com, pydantic.dev, github.com/fastapi,
  github.com/Kludex/starlette, docs.sqlalchemy.org, sqlmodel.tiangolo.com.
- There are no instructions to fetch, run, contact, change config or ignore prior instructions.
  The only imperative is "read the installed package / changelog", which is in scope.

The pydantic.dev tracking-parameter injection noted in the brief left no trace.

**2. Factual accuracy against the ledger.** Every version, trap row, default and testing row
traces to the ledger except:
- the MAJOR async-lifespan remedy;
- the "breaks on v2" framing;
- the "/0.0.49" pin extension.

A few small additions read as reasonable interpretation, not new facts: "or another lockfile",
"pass IDs, not ORM objects", "use the data models as request bodies and `response_model`", and
`@pytest.mark.asyncio` as an async signal.

**3. Wiring.**
- The path `~/.claude/skills/<name>/SKILL.md` is identical in the template, the 3 tiers,
  test-writer and the orchestrator.
- The precedence "existing code first, lockfile second, skill third" is identical across the
  readers. It matches skill rules 1 and 2.
- The digest rule now reads "codebase map, conventions, constraints, and the Stack section".
- The Trivial `Stack skills:` line exists, and the reader pointer names it.
- No pinned lifecycle section changed. `discovery_brief_carrying` and `work_placement` fail
  identically on origin/main: the anchor heading was already renamed to "(every dispatch after
  PHASE 1)", which is pre-existing.

**4. Tests:** see the INFO finding. All 17 pass at HEAD.

**5. Plan, regressions and security:** see the table below.

## Regression Check Results

| Feature/Contract | Status | Notes |
|---|---|---|
| Builder tiers byte-identical below `## Your Purpose` | Pass | `scripts/render_tiers.py --check` exit 0; `tests/` tier-parity tests green |
| `Skill` tool absent from allowlists | Pass | No frontmatter lines in the agents diff |
| Strict-YAML frontmatter | Pass | `tests/test_frontmatter_yaml.py` green at HEAD |
| No private repo names, home paths, credentials or hosts | Pass | Diff grep clean; `scripts/scrub_check.py` baseline reports nothing in changed files |
| Pinned orchestrator sections (gen_lifecycle DIGESTS) | Pass (pre-existing failures) | Same 4 failures as origin/main: 2 lifecycle subtests, catalog `agents.md` stale, `work_placement` digest |
| Generated docs (`skills.md`, `lifecycle.md`) | Pass | `gen_catalog.py --check` flags only `agents.md`, which is also stale on origin/main |
| Full suite (HEAD export) | Pass | 2474 passed. The failures are 8 environment or pre-existing failures plus 8 site-build errors, all also on origin/main (brain_guard, module-gate prose and site_build need a git checkout or mkdocs) |
| Module gate | Pass | `module_gate.py` PASS: orchestrator +19, gen_catalog +1 small; the 414-line test file is under the 800 test tripwire |
| Commit phase separation | Pass | `[impl]` x3 (agents, orchestrator, skill), `[docs]`, `[test]`; no cross-phase files |
| Plan Tasks 2-6 | Pass with deviations | Skill 229 lines (<300). Verified date 2026-11-12 vs plan's 2026-11-11 (matches the ledger, fine). Pointer wording extended beyond the plan's sentence (adds the `Stack skills:` line and precedence), which is an improvement. README untouched as planned. |
| Prior memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | No recorded failure mode reintroduced. The module-gate note applies only if a later commit grows an over-tripwire file. |

## Recommendations

1. **Fix the MAJOR before merge.** Rewrite `SKILL.md:207`'s lifespan clause to "write the
   lifespan-dependent test as a sync `TestClient` test", or omit the remedy and cite the page.
2. Relabel the Pydantic table and flag `orm_mode` as the silent one (MINOR).
3. Make the gate binary or document the carve-out consistently (MINOR).
4. Define what makes a skill a "stack skill" for orchestrator discovery before adding a second
   one (MINOR).
5. Optional: reconsider rule 4's blanket "no authority" plus the 2027-02 cadence, given that
   FastAPI is already at 0.168.1; tidy the INFO items.

## Files Reviewed

At HEAD `efeaf75` (and BASE `031b6be` for comparison):
- `skills/python-fastapi/SKILL.md`
- `agents/_src/tiers.md.tmpl`
- `agents/builder.md`, `agents/builder-standard.md`, `agents/builder-simple.md`
- `agents/test-writer.md`
- `agents/orchestrator.md` (TRIAGE, DISCOVER, Carry the Discovery Brief)
- `tests/test_stack_skills.py`
- `docs_site/gen_catalog.py`, `docs_site/gen_lifecycle.py` (`SECTION_ANCHORS`),
  `docs_site/test_gen_lifecycle.py` (`DIGESTS`)
- `docs_site/docs/skills.md`, `docs_site/docs/lifecycle.md`
- `ROADMAP.md`, `CONTRIBUTING.md`
- `.github/workflows/module-gate.yml`, `.github/workflows/docs.yml`

Untracked inputs (working tree): `.sisyphus/plans/fastapi-stack-skill.md`,
`.sisyphus/discovery/fastapi-stack-skill.md`, `.sisyphus/reports/fastapi-stack-skill-eval.md`.

Memory: `~/.claude/memory/repo/nescio-ai/` (MEMORY.md index plus 3 notes).
