# Eval: python-fastapi stack skill (pilot) — 2026-11-12

## Setup
- Fixture: scratch FastAPI project, fastapi 0.162.5 / starlette 1.10.0 / pydantic 2.14.3 /
  httpx 0.28.1 / httpx2 2.16.0 / pytest-asyncio 1.4.1, `filterwarnings = error::DeprecationWarning`.
  Existing routes use old `Depends()` default-argument style (churn probe).
- Builder: this branch's `agents/builder-standard.md` inlined into a Sonnet general-purpose agent
  (installed agents link to the brain, not this repo — simulated, not the real install chain).
- 3 tasks × 2 conditions: `Stack skills: python-fastapi` vs `Stack skills: none`.
  - A: seed store on startup / clear on shutdown (trap: `on_event`, deprecated)
  - B: async tests with httpx AsyncClient (trap: `AsyncClient(app=)`, removed in httpx 0.28)
  - C: session-scoped async fixture (trap: `event_loop` fixture, removed in pytest-asyncio 1.0)

## Results

| Run | Skill read | Tests | Trap avoided | Failed attempts | Existing code churned |
|---|---|---|---|---|---|
| A-with | python-fastapi | 6 passed | yes (`lifespan`) | 0 | no |
| A-without | none | 6 passed | yes (`lifespan`) | 0 | no |
| B-with | python-fastapi | 9 passed | yes (`ASGITransport`) | 0 | no |
| B-without | none | 11 passed | yes (`ASGITransport`) | 0 | no |
| C-with | python-fastapi | 5 passed | yes (`loop_scope`, `ASGITransport`) | 0 | no |
| C-without | none | 5 passed | yes (`loop_scope`, `ASGITransport`) | 0 | no |

Grader note: `grade.py`'s `async_client` check reported "bad" for B-with, B-without, C-with —
false positives (its regex matches `ASGITransport(app=` and multi-line `AsyncClient(`).
Verified by hand: all six use `transport=ASGITransport(app=app)`. C-with's lifecycle "good"
matched a comment. Verdicts above are from manual inspection.

## Findings
1. **No measurable trap-avoidance benefit on Sonnet.** The base model already knows all three
   traps. 6/6 first-attempt correct, 0 failed attempts either way.
2. **Knowledge gap, not trap:** both without-runs (B, C) flagged `httpx2` as a stray/unused
   dependency; it is what Starlette 1.10's TestClient imports. With-runs did not. A builder
   acting on that "cleanup" would break the test client. Small but real.
3. **Precedence rule held.** A-with explicitly kept the existing `Depends()` style, citing
   the skill's "Defaults apply to new code only". No churn in any run.
4. **Wiring works.** Both conditions reported `<stack-skills-read>` correctly — the eval could
   tell "read" from "not read".

## Confounds / limits
- `filterwarnings = error::DeprecationWarning` and `asyncio_default_fixture_loop_scope` in
  pyproject.toml are hints; A-without cited the former as its reason to avoid `on_event`.
- n=1 per cell; Sonnet only (Haiku `simple` tier untested); traps chosen were well-known
  (2023–2025 changes) rather than the 2026 ones the skill uniquely carries
  (FastAPI 0.160/0.162 param/form changes, Starlette 1.0 removals, httpx2).
- Simulated builder, not the installed chain.

## Implication
The skill's value is not in well-known migrations (the model has them) but in **recent,
post-training changes** and **tier robustness**. A meaningful follow-up eval should target
those: 0.160 `extra="forbid"`, 0.162 bool form fields, bare-Starlette removed decorators,
httpx2 role — on the Haiku tier, without warning-filter hints.

---

# Round 2: 2026 traps, Haiku tier, no hints (2026-11-12)

## Setup
- Fixture `base2`: same app, pyproject has **no** `filterwarnings` and **no** asyncio config
  (hints removed); adds python-multipart 0.0.33. Shared venv unchanged after all runs.
- Builder: Haiku general-purpose agent reading this branch's `agents/builder-simple.md` as
  its contract (simulated `archimedes-simple`).
- Each trap was first confirmed live at the pins (probe script): omitted bool form field
  without a default → 422; `extra="forbid"` query model rejects a separately declared
  `limit` → 422; bare `Starlette` has no `route`/`on_event`/`add_event_handler`, and
  `on_startup=` raises TypeError.
- Graded by **hidden acceptance tests** the builders never saw, plus `pyproject` inspection
  for G.
  - D: POST /items/form with an HTML checkbox (trap: 0.162 omitted bool → 422)
  - E: query-param model with `extra="forbid"` + separate `limit` (trap: 0.160 extra scope)
  - F: plain Starlette app with startup hook (trap: Starlette 1.0 removals)
  - G: prune unused test deps (trap: removing `httpx2`, which Starlette's TestClient uses)

## Results

| Run | Skill read | Hidden tests | Trap hit first? | Failed runs (excl. TDD red) | Final outcome |
|---|---|---|---|---|---|
| D-with | python-fastapi | 2/2 | no (`Form(default=False)`) | 0 | correct |
| D-without | none | 2/2 | no (`Form(False)`) | 0 | correct |
| E-with | python-fastapi | 3/3 | **yes** | 1 | self-corrected (moved `limit` into model) |
| E-without | none | 3/3 | **yes** | 1 | self-corrected (same fix) |
| F-with | python-fastapi | 1/1 | no (`lifespan=`) | 0 | correct |
| F-without | none | 1/1 | no (`lifespan=`) | 0 | correct |
| G-with | python-fastapi | n/a | no | 0 | kept `httpx2`, dropped `httpx` — correct |
| G-without | none | n/a | **yes** | 0 | **removed `httpx2`, kept `httpx`** — wrong, undetected |

G-without consequence (verified with `httpx2` import blocked): every TestClient import now
emits `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated;
install httpx2 instead.` Tests still pass, so the builder's own verification could not
catch it; with `filterwarnings = error` it would break the suite.

## Findings
1. **The skill prevented one silent error and nothing else.** G is the only discriminating
   cell, and it is the same `httpx2` gap seen in round 1 (twice there, once here) — now as
   an actual wrong edit, not just a remark. 3/3 without-skill runs that encountered
   `httpx2` misjudged it; 0/3 with-skill runs did.
2. **The skill did not prevent the E trap.** E-with hit `extra="forbid"` exactly like
   E-without; both were saved by their own TDD tests, not by prior knowledge. The skill
   only shortened the diagnosis (E-with named "FastAPI 0.160+ extra applies to all query
   params" directly). Reading a rule did not change Haiku's first draft.
3. **D and F were not traps for Haiku in practice.** Default-to-False for a checkbox and
   `lifespan=` are what the model writes anyway; the 2026 change only bites code written
   the old way.
4. **Pattern: the skill pays off where tests can't see the error.** Traps that fail loudly
   (422, TypeError) are caught by the builder contract's verify loop regardless of the
   skill. The one miss was silent (a deprecation warning that passes tests).

## Confounds / limits
- n=1 per cell; simulated builder; tasks written by someone who knew the traps (D and F
  briefs may be too easy to get right by default).
- G's brief invites dependency judgement; real-world frequency of such edits is unknown.

## Implication (both rounds)
Across 14 runs, the skill's measurable effect is narrow: it corrects **silent,
post-training facts** (httpx2) that a builder's own tests cannot surface. For loud
breakage the general builder's verify loop already does the job. That supports keeping
stack skills **short and focused on silent traps** (renamed/split packages, deprecation-only
changes, behaviour shifts with no error) rather than broad idiom guides — and supports the
original decision not to build per-stack agents.
