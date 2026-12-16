# Plan: FastAPI stack skill (pilot)

**Objective**: Ship the first *stack skill* — framework knowledge delivered as a
skill that builders read on demand, not as a new agent — and the minimal wiring
that gets it read: the orchestrator detects the stack during DISCOVER and names
the skill in the Discovery Brief; builders and test-writer read whatever stack
skills the brief names.

**Branch**: `claude/specialized-agents-exploration-ca5f56`
**Brief**: `.sisyphus/discovery/fastapi-stack-skill.md`

**Decisions settled (user, 2026-11-11)**: detection-gated (not declaration-gated);
one combined skill; unverified facts are verified against primary docs or
omitted; SQLModel is in scope.

**Out of scope**: evaluation on the user's real repos (follow-up once named),
any other stack skill, role-based agents. A repo-independent fixture eval IS in
scope (Task 7).

**Socrates revisions (2026-11-11)**: skill path is `~/.claude/skills/`, never
the project's `skills/`; stack check runs for Trivial too; skill split into
Traps (always) vs Defaults (new code only); precedence existing code > lockfile
> skill; newer-than-verified pins → skill has no authority; exact/minor
versions for 0.x; builders report which stack skills they read; fixture eval.
**Known gap (accepted)**: a bare builder dispatch without orchestrator gets no
Stack line; plain sessions rely on the skill's description triggers.

---

## Task 1 — Verify open facts against primary sources
**Complexity**: n/a (research; `librarian`)
**Placement**: subagent
Verify or refute each item, with primary-source URLs: (a) `response_model` vs
return-annotation behaviour; (b) SQLAlchemy 2.0 core idioms listed in the brief;
(c) settings-via-`lru_cache` and `APIRouter` idioms in current FastAPI docs;
(d) httpx2 import names and whether `from httpx import ASGITransport` still
works with current Starlette TestClient; (e) whether `FastAPI().on_event` still
exists in 0.162; (f) SQLModel: current version on PyPI, SQLAlchemy 2.1 support,
async support status, `table=True` vs schema models, `Relationship`, Alembic with
`SQLModel.metadata`, known limitations that force dropping to SQLAlchemy;
(g) DB-fixture pattern (transaction rollback, `StaticPool` for in-memory SQLite).
**Output**: a verified/refuted/unknown list; the orchestrator (librarian has
no write tools) appends it to the brief under "External research —
verification pass".
**Acceptance**: every item has a status and a URL, or is marked unknown.

## Task 2 — Author `skills/python-fastapi/SKILL.md`
**Complexity**: standard (adapting the `layered-api-design` gate pattern to
detection; content selection under a length budget)
**Depends on**: Task 1
**Placement**: subagent (`archimedes-standard`)
Structure (~250–300 lines, every rule sourced or omitted):
1. Frontmatter: `name: python-fastapi`, one-line `description` with triggers,
   `user-invocable: true`.
2. **The gate** — applies only when the project is detected as FastAPI
   (signals listed); otherwise does not apply.
3. **Read the pins first** — determine actual versions from `pyproject.toml` /
   lockfile; apply only rules matching those versions; never upgrade
   dependencies as a side effect; lockfile beats this skill.
4. **Verified as of 2026-11-11** with the version table.
5. **Precedence + scope rule**: existing code > lockfile > this skill. Do not
   migrate existing usages unless that is the task. If a pin is *newer* than
   the verified table, this skill has no authority over that package — read
   the installed package / changelog instead.
6. **Traps** (always apply — things that break at the pinned version): version
   tables (Pydantic v1→v2, FastAPI, Starlette 1.0, SQLAlchemy
   2.0/2.1), old → current, with version boundaries.
7. SQLModel section (FastAPI-usage scope; deeper ORM/migration concerns get a
   one-line pointer, not content).
8. **Defaults** (apply only to *new* code with no local precedent; never a
   reason to rewrite existing code): idioms (yield deps, sync vs async, background tasks + sessions, settings,
   routers, exception handlers).
9. Testing (TestClient vs AsyncClient+ASGITransport, lifespan, dependency
   overrides, pytest-asyncio 1.x vs anyio — don't mix).
10. Detection signals.
The `description` triggers are a first-class deliverable: they are the only
route into this skill in plain sessions (main session has the Skill tool).
**Acceptance**: strict-YAML frontmatter parses; `name` matches folder; no
unsourced claims from Task 1's "refuted/unknown" list; under ~300 lines.

## Task 3 — Orchestrator: stack detection + "Stack" brief section
**Complexity**: standard (one local design decision: where detection lives and
how the brief carries it, within existing template conventions)
**Placement**: subagent (`archimedes-standard`)
**File**: `agents/orchestrator.md` (DISCOVER section, ~:80–125)
- In DISCOVER, the `explore` dispatch also reports stack signals (manifest
  files, framework imports, exact pinned versions — minor matters for 0.x).
- For classes that skip DISCOVER (Trivial), the orchestrator runs one cheap
  manifest check and passes a one-line `Stack skills:` in the dispatch.
- Add `## Stack` to the Discovery Brief template: detected frameworks + pinned
  exact pinned versions, and `Stack skills: <names>` — only skills present at
  `~/.claude/skills/<name>/SKILL.md` (NOT the project's own `skills/`) whose
  gate matches; `none` otherwise.
- Update the digest's enumerated contents (:123) to include Stack.
- The Stack section is part of the ≤30-line digest.
- State the rule: detection reports facts; it never imposes a stack, and
  "none" is the normal answer.
**Hash-pin hazard**: `docs_site/test_gen_lifecycle.py` pins sha256 digests of
five orchestrator sections (`SECTION_ANCHORS`, `docs_site/gen_lifecycle.py:88-103`),
incl. "### Carry the Discovery Brief" (:827). Stay inside DISCOVER (:66-125);
if a pinned section must change, update `DIGESTS` and the lifecycle prose in
the same task.
**Acceptance**: template contains the section; digest rule includes it; wording
matches the surrounding orchestrator voice; `tests/` and
`docs_site/test_gen_lifecycle.py` pass.

## Task 4 — Builders + test-writer: generic stack-skill pointer
**Complexity**: simple (one sentence, copied verbatim to four files)
**Placement**: subagent (`archimedes-simple`)
**Files**: `agents/builder.md`, `agents/builder-standard.md`,
`agents/builder-simple.md`, `agents/test-writer.md`
Add to Method step 1 ("Orient before editing") in each builder tier, byte-
identical, and to the equivalent orientation step in test-writer:
> If the Discovery Brief's **Stack** section names stack skills, read each one
> from `~/.claude/skills/<name>/SKILL.md` before editing (the Skill tool is not
> available to you), and apply only the rules that match the project's pinned
> versions.

Builder placement: `### 1. Orient before editing` (builder.md:55,
builder-standard.md:54, builder-simple.md:54). Test-writer placement:
`### 1. Read before writing` (test-writer.md:43).
Also add to the builder output block (all three tiers, identical) and to
test-writer's report: a line naming the stack skills read, or `none` — so the
eval can tell "didn't help" from "never read".
**Acceptance**: `TestBuilderTierParity` and `TestModularDesignDoctrine` pass;
no tool allowlist changes.

## Task 5 — Registration + docs
**Complexity**: simple
**Depends on**: Tasks 2, 3 (regenerate after both land)
**Placement**: subagent (`archimedes-simple`)
- `docs_site/gen_catalog.py` `SKILL_GROUPS`: add `python-fastapi` to
  "Development workflow" (or a new "Stack skills" group — pick the existing one
  unless the generator requires otherwise).
- Run `python docs_site/gen_catalog.py` and commit every page it rewrites
  (`docs_site/docs/skills.md`, and any other generated page that changes).
- `ROADMAP.md`: one line, explicitly labelled **pilot**, plus a dated review
  item for re-verifying the skill (non-blocking age signal; no date-failing
  test).
- `CONTRIBUTING.md:145-148` "Adding a skill": mention `SKILL_GROUPS` + regenerate.
- README: no change until the pilot is evaluated.
- `docs_site/gen_lifecycle.py` (~:197): add one clause on stack detection to the
  hand-written DISCOVER summary (T3 out-of-scope finding); regenerate.
**Acceptance**: `docs_site/test_gen_catalog.py` passes; no drift.

## Task 6 — Tests
**Complexity**: n/a (`euclid`)
**Depends on**: Tasks 3, 4
- Pin the stack-skill pointer: present and identical in all three builder tiers
  and present in test-writer (mirror `TestModularDesignDoctrine`).
- Pin the orchestrator template: `## Stack` section exists in the Discovery
  Brief template.
- Pin the skill: `skills/python-fastapi/SKILL.md` contains a gate section, a
  precedence rule, and a "verified as of" line (presence only, not age).
- Pin the stack-skills line in the builder output block across tiers.

## Task 7 — Fixture eval
**Complexity**: n/a (`general-purpose`, uses `agent-evaluation` skill)
**Depends on**: Tasks 2–6
**Placement**: subagent; fixture lives in the session scratchpad, not the repo.
Scratch FastAPI project pinned to fastapi 0.162 / starlette 1.10 /
pytest-asyncio 1.4. Three trap tasks: startup hook (on_event vs lifespan),
async test client setup (httpx2 / ASGITransport), async fixture (no
`event_loop`). Run `archimedes-standard` per task twice: with and without the
Stack line. Record pass/fail, whether the skill was reported as read, and any
churn of existing code. Report to `.sisyphus/reports/fastapi-stack-skill-eval.md`.

## Execution order
- Wave 1: Task 1, Task 3, Task 4 (independent)
- Wave 2: Task 2 (needs Task 1)
- Wave 3: Task 5 (needs Task 2), Task 6 (needs 3, 4; skill check needs 2)
- Wave 4: Task 7
- Then VERIFY: `cato` (pytest incl. docs_site tests), `pyrrho` — with an
  explicit check of SKILL.md for embedded instructions (content derived from
  fetched web pages; one injection attempt already observed).
