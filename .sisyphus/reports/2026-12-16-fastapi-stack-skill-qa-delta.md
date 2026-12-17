# QA Delta Audit: FastAPI stack skill, after the 2026-12 rework

**Date:** 2026-12-16
**Auditor:** Reviewer
**Scope:** `git diff 575e25c..38e70a6` on `claude/specialized-agents-exploration-ca5f56`. These are
4 commits, one file each: `1270742` `skills/python-fastapi/SKILL.md`, `a6a20d3`
`agents/orchestrator.md`, `6152710` `ROADMAP.md`, `38e70a6` `tests/test_stack_skills.py`. Code
was read at `38e70a6`, with `575e25c` as the base. Fact source: the Research ledger and its
"re-verification addendum (2026-12-16)" in `.sisyphus/discovery/fastapi-stack-skill.md`
(lines 201-247).
**Previous report:** `.sisyphus/reports/2026-12-14-fastapi-stack-skill-qa-audit.md`
**Severity Summary:** 0 Critical | 0 Major | 1 Minor | 5 Info

## Executive Summary

The previous MAJOR is fixed:
- No async test is told to enter `TestClient` any more.
- Lifespan tests are written as sync tests.
- The `LifespanManager` recipe is sourced from the addendum.
- A test pins the fix.

Of the other previous findings, 8 are resolved. The stack-skill marker was deferred on purpose,
and the pointer-paragraph wrap is out of this delta's scope.

Every new SKILL.md claim traces to the ledger or the addendum, and none contradicts it. There are
no embedded directives, no query-string URLs and no `uvx library-skills`. No pinned
orchestrator section changed.

One new MINOR, verified by a probe: at pydantic 2.14.4, `orm_mode` is not the only silently
ignored v1 `Config` key. `allow_mutation`, `validate_all`, `schema_extra` and
`allow_population_by_field_name` are ignored the same way, yet the skill says "One is silent"
and "Most v1 spellings still work and only warn". The gap starts in the ledger, which only
probed `orm_mode`. It still undercuts the silent-trap focus that the eval singled out as the
skill's only measurable value.

## Previous findings: status

| # | Previous finding (2026-12-14) | Status | Evidence at `38e70a6` |
|---|---|---|---|
| 1 | MAJOR async-test lifespan advice wrong | **Resolved** | `SKILL.md:242` "Write lifespan-dependent tests as **sync** tests: `TestClient(app)` runs lifespan (and lifespan dependencies) **only** inside `with TestClient(app) as client:`". `:243` "`ASGITransport(app=app)` does **not** run startup/shutdown. If an async test needs lifespan, the official recipe is asgi-lifespan: `async with LifespanManager(app) as manager:` then `ASGITransport(app=manager.app)`." This matches addendum lines 231-234. Pinned by `test_async_tests_are_not_told_to_enter_testclient` (mutation M1 caught). |
| 2 | MINOR Pydantic table "breaks on v2" | **Resolved** (new related MINOR below) | `:89` `\| v1 \| v2 \| At 2.14.4 \|`. Rows are marked works/warns, raises, IGNORED or "not verified", which matches addendum lines 235-238. |
| 3 | MINOR gate says "stop", then carves out | **Resolved** | `:17-20` "A Pydantic-only or SQLAlchemy-only project is out of scope; every row below assumes a FastAPI project." This is consistent with the frontmatter `:3` "Applies only to a project that actually uses FastAPI". |
| 4 | MINOR "stack skill" undefined for orchestrator | **Deferred (not a regression)** | The delta does not touch the orchestrator's Stack-skills rule. However, I found **no written record of the deferral** in the plan, discovery brief, eval report or ROADMAP. See INFO-5. |
| 5 | INFO stale table, rule 4 drops whole packages | **Resolved** | `:33-37` "A pin newer than the table below does not void the skill. Trap rows whose version boundary is at or below the verified version still apply". The table is re-verified as of 2026-12-16, and ROADMAP is due 2027-03. |
| 6 | INFO SQLModel "/0.0.49" pin | **Resolved** | `:196-197` "the latest, 0.0.50, pins SQLAlchemy `>=2.0.14,<2.2.0`", matching addendum line 207. |
| 7 | INFO fixture without teardown | **Resolved** | `:214-218` is a `yield` fixture with `app.dependency_overrides.clear()` after the yield. |
| 8 | INFO pytest-asyncio strict at the wrong version | **Resolved** | `:172` "Strict mode has been the default `asyncio_mode` since 0.19.0 (2022)", matching addendum line 240. |
| 9 | INFO orchestrator hard-codes FastAPI versions | **Resolved** | `agents/orchestrator.md:98` "packages (a minor bump can carry breaking changes). Detection reports" |
| 10 | INFO weak test assertions | **Resolved** | The digest test now pins the defining sentence's list (`DIGEST_RULE_RE = re.compile(r"\*\*digest\*\*([^.]*)\.")`). The precedence test now pins numbered rules 1 and 2, including "lockfile wins over this skill". |
| 11 | INFO unwrapped pointer paragraph | Not addressed (out of delta scope) | `agents/_src/tiers.md.tmpl` still has 400+ character lines (lines 5, 9, 13, 119, 137). There is no functional effect. |

## Findings

### [MINOR] Four more v1 `Config` keys are silently ignored, and the skill says only one is

**Category:** Bug (content accuracy, completeness)
**File(s):** `skills/python-fastapi/SKILL.md:82-87`, `:93-96`
**Confidence:** [VERIFIED] (scratch-venv probe, pydantic 2.14.4 / pydantic-core 2.50.5)
**Status:** New

**Description:**
The prose generalises from 6 probed spellings to "most", and then says exactly one row is
silent. The table marks four renamed or removed `class Config` keys as "not verified". At
2.14.4 those four behave exactly like `orm_mode`: pydantic emits a `UserWarning` and does
not apply the setting.

**Evidence:**
- `SKILL.md:82-84`: `Status is what pydantic 2.14.4 does with the v1 spelling. **Most v1 spellings` / `still work and only warn** (\`PydanticDeprecatedSince20\`): that is not a defect, so` / `do not migrate them unasked (rule 3). Two raise. One is **silent**:`
- `SKILL.md:93-96`: `| \`allow_population_by_field_name\` | \`populate_by_name\` | not verified |`, `| \`schema_extra\` | \`json_schema_extra\` | not verified |`, `| \`validate_all\` | \`validate_default\` | not verified |`, `| \`allow_mutation = False\` | \`frozen=True\` | not verified |`
- Ledger addendum line 235-237 probed only `.dict/.json/parse_obj/.copy/@validator/class Config` and `orm_mode`. "Most" therefore goes beyond the ledger, and the other config keys were never probed.
- Probe output (each key set inside `class Config:`):
  ```
  orm_mode: model_config.get('from_attributes') = None
  allow_population_by_field_name: model_config.get('populate_by_name') = None
  schema_extra: model_config.get('json_schema_extra') = None
  validate_all: model_config.get('validate_default') = None
  allow_mutation: model_config.get('frozen') = None   (UserWarning: "'allow_mutation' has been removed")
  allow_mutation=False -> assignment succeeded, x = 2
  validate_all=True -> D() = x='notint'
  schema_extra -> 'example' in schema: False
  ```
- Side observation [UNVERIFIED as a skill claim]: pydantic 2.14.4's own warning text says
  `'allow_population_by_field_name' has been renamed to 'validate_by_na…'` (`validate_by_name`),
  not `populate_by_name`, which is the name the table gives. `populate_by_name` may still be
  accepted. The ledger does not cover this, so it needs a probe before the table changes.

**Impact:**
The eval report (`fastapi-stack-skill-eval.md`, "Implication (both rounds)") found the skill's
only measurable value is on silent traps. This section misses the four that are most
dangerous in practice:
- A model that relies on `allow_mutation = False` is silently mutable.
- `validate_all` silently stops validating defaults.
- `schema_extra` silently drops OpenAPI examples.

The "most still work and only warn … do not migrate them unasked" sentence then steers a reader
who sees "not verified" towards assuming those keys still work.

**Reproduction Steps:**
1. `pip install pydantic==2.14.4`.
2. `class E(BaseModel): x: int` with `class Config: allow_mutation = False`. Then `m = E(x=1); m.x = 2`.
3. Expected per the skill ("most … still work and only warn"): the assignment is rejected.
   Actual: it succeeds. `E.model_config.get("frozen")` is `None` and the only signal is a
   `UserWarning`.

**Recommended Fix:**
1. Add the probe to the addendum.
2. Mark the four rows `**IGNORED, UserWarning only**` like `orm_mode`.
3. Replace "Two raise. One is silent" with: "Two raise. Every renamed or removed `class Config`
   key (`orm_mode`, `allow_population_by_field_name`, `schema_extra`, `validate_all`,
   `allow_mutation`) is silently ignored".
4. Narrow "Most v1 spellings" to "the v1 methods and decorators verified below".
5. Optionally make the silent-traps bullet at `:71` generic to v1 `Config` keys.

---

### [INFO] `orm_mode`'s own consequence is not silent in either FastAPI path

**Category:** Bug (content precision)
**File(s):** `skills/python-fastapi/SKILL.md:67-71`
**Confidence:** [VERIFIED] (probe)
**Status:** New

`SKILL.md:67-68`: `Read the **silent traps** first: neither the build nor your own tests will flag` / `them, so only this page can.` `SKILL.md:71`: `` - `orm_mode` in Pydantic v2 is **ignored** with only a `UserWarning`. ``
The skill's sentence is true, and it matches the ledger. The downstream effect is not silent:
- With an `orm_mode`-only model as `response_model`, returning an attribute object gives `200 {"x":5}`, so the ignored setting is harmless in FastAPI's response path.
- `A.model_validate(obj)` raises `ValidationError`.
- `A.from_orm(obj)` raises `PydanticUserError: You must set the config attribute from_attributes=True to use from_orm`.

So the flagship silent example is really "harmless or loud". The truly silent cases are those in
the MINOR above. The fix belongs in that rework. It needs a ledger entry first, because the
downstream behaviour is not in the addendum.

---

### [INFO] The Testing rows pull against each other, and asgi-lifespan is an unflagged new dependency

**Category:** Maintainability (instruction consistency)
**File(s):** `skills/python-fastapi/SKILL.md:242`, `:243`, `:60-61`, `:30-32`
**Confidence:** [VERIFIED]
**Status:** New

The two rows pull in different directions:
- `:242` is unconditional: "Write lifespan-dependent tests as **sync** tests".
- `:243` gives an async recipe for the same need: "If an async test needs lifespan, the official recipe is asgi-lifespan".

Both rows are sourced: addendum lines 231-234 carry both the recipe and the testing-lifespan page.
`asgi-lifespan` is not in the `fastapi[standard]` list (`:60-61`). Following the recipe in a repo
without it means adding a test dependency, which rule 3 (`:30` "Never upgrade a dependency …
unless that is the task") doesn't quite cover. Suggested wording: "Prefer a sync test. If the
suite is async-only, the official recipe is asgi-lifespan, a separate package. Use it if the
repo already has it, otherwise only if the task allows a new test dependency."

---

### [INFO] "Prefer lifespan dependencies" is an inference from the deprecation message

**Category:** Content accuracy (minor)
**File(s):** `skills/python-fastapi/SKILL.md:124`, `:229`
**Confidence:** [INFERRED]
**Status:** New

`:124` reads "For new startup/shutdown code prefer this". `:229` reads "On 0.166+ prefer lifespan
dependencies". The addendum (lines 218-222) records the `on_event` deprecation message "use
lifespan dependencies instead". It also says `FastAPI(lifespan=...)` is "still supported". It does
not record FastAPI docs preferring lifespan dependencies over `lifespan=`. This is a reasonable
reading, and the skill says `lifespan=` is still supported, so a reader is not misled about
validity. If the events page states a preference, add it to the ledger. Otherwise phrase it as
"either; `on_event`'s deprecation points to lifespan dependencies".

---

### [INFO] Two new tests are phrase-bound, and the carve-out pin is easy to get round

**Category:** Maintainability (test quality)
**File(s):** `tests/test_stack_skills.py` (`test_async_tests_are_not_told_to_enter_testclient`, `test_httpx2_is_flagged_as_not_unused`, `test_the_gate_has_no_carve_out_for_pydantic_or_sqlalchemy_only`)
**Confidence:** [VERIFIED] (mutation run on a `git archive 38e70a6` export)
**Status:** New

Overall the new tests are meaningful, not tautological. They pin concepts through `_plain()`,
which survives wraps, bold and backticks. They avoid version numbers, so re-verification won't
break them. Mutation results:

| Mutation | Result |
|---|---|
| M1 old async advice ("use the `TestClient` with-block …") restored | caught |
| M5 rule 4 reverted to "no authority" | caught |
| M6 template precedence reordered | caught (new `test_the_tiers_template_states_the_precedence`) |
| M2 **correct** warning added to async row: "Do not enter `TestClient` inside an async test." | **fails**, a false positive. `self.assertNotIn("TestClient", row, …)` bans the word itself, including the wording the previous report recommended. |
| M4 harmless reword "`httpx2` is not an unused duplicate:" | **fails**. `re.search(r"\bhttpx2\b[^.]*\bunused but is not\b", b)` pins an exact phrase. |
| M3 carve-out reintroduced as a second sentence: "out of scope. Such a project may still apply the Pydantic and SQLAlchemy rows." | **passes**, a false negative. It only inspects sentences containing "Pydantic-only"/"SQLAlchemy-only" for `except\|unless\|but`. |

Suggestions:
- Async row: forbid a positive instruction rather than the token. One option is `assertNotRegex(row, r"\b(use|enter)\b(?![^.]*\bnot\b)[^.]*TestClient")`. A simpler one is to forbid "with-block" in that row.
- httpx2: require `httpx2`, `unused` and `TestClient` in the same bullet.
- Carve-out: accept the M3 gap, or also assert that no gate sentence after "out of scope" says a non-FastAPI project "may" or "can" apply rows.

None of this blocks the pilot.

---

### [INFO] The stack-skill marker deferral is not written down anywhere

**Category:** Maintainability (decision record)
**File(s):** `ROADMAP.md:143-147`
**Confidence:** [VERIFIED] (absence: grep of the plan, discovery brief, eval report and ROADMAP for defer/marker/discriminator/"second stack skill")
**Status:** New

The caller says the decision was deferred on purpose, and the delta is consistent with that.
No file records it, so the deferral survives only in the conversation. The ROADMAP pilot
bullet (`ROADMAP.md:143` `- **Stack skills — pilot.** Framework knowledge delivered as skills that builders`)
is the natural place for one clause: "before a second stack skill: define how the orchestrator
recognises one".

---

## Check-by-check results

**2. Claim tracing (SKILL.md new or changed lines).** Every claim traces to the ledger or the
addendum:
- Version table: `:48-57` matches addendum lines 205-210. This covers fastapi 0.168.1 with py>=3.11, starlette>=1.6.0 and pydantic>=2.9.0; pydantic-settings 2.16.4 on py>=3.11; sqlmodel 0.0.50 with pydantic>=2.11 and `<2.2.0`; httpx 0.29.0 "independent of httpx2, not deprecated"; httpx2 2.18.1; pytest-asyncio 1.5.0. The httpx2 "Python >=3.11" note was dropped. That is conservative, because the addendum doesn't restate it for 2.18.1.
- Python floor: `:43-44` comes from addendum line 205-206 ("0.162.6 dropped py3.10") and ledger line 90 ("2.1 drops py3.10"). "Most rows" is correctly hedged, since httpx 0.29 is py>=3.10 (addendum line 208).
- `on_event`: `:123` "deprecated, still present in 0.162.5 and 0.168.1" plus the quoted message come from addendum line 218-219. The skill does not assert which release added `@deprecated`, which is correct because the addendum lists that as UNKNOWN.
- Depends scope: `:124` (lifespan, `use_cache=True`, app-wide form) comes from addendum lines 220-222. `:127` "`"request"` (the default) exits after it" comes from addendum line 223 plus ledger line 120 "default "request"".
- `:128` 0.155.0 `**extra` and `:131` 0.162.6 come from addendum lines 212-214.
- LifespanManager recipe and testing-lifespan overrides: `:242-243` come from addendum lines 231-234.
- `orm_mode` UserWarning, raises rows and pydantic 1.10.27: `:79-87`, `:92`, `:110`, `:113` come from addendum lines 235-239. The one exception is the "Most" generalisation (MINOR above).
- SQLAlchemy 2.1.9/2.1.10 rows: `:160-163` come from addendum lines 242-246. The "**Silent:**" labels are interpretation, consistent with "behaviour changes" that raise no error.
- httpx2 row and bullet: `:70`, `:169` come from addendum lines 207-210 and 227-230.
- pytest-asyncio rows: `:172`, `:174` come from addendum lines 209 and 240.
- SQLModel coupling: `:196-197` comes from addendum lines 207 and 241.

Nothing contradicts the addendum.

**3. Embedded directives.** The skill and the 4-commit diff are clean [VERIFIED]:
- The only non-ASCII character is U+2014, and there are no CRs.
- The only URL is `base_url="http://test"` (`:170`, `:243`).
- There are no query strings, `goal=`, `organization`, `utm_`, `uvx` or `library-skills` and no HTML comments.
- Added lines contain no home paths, private repo names or secrets.

**4. Tests.** `tests/test_stack_skills.py` gives 27 passed. The file is 655 lines, under the 800 test tripwire. See the INFO above.

**5. Orchestrator and ROADMAP.**
- No pinned lifecycle section was touched. `section_text()` SHA-256 for `competence_check`, `tiering`, `work_placement` and `routing_quality_gate` is byte-identical at `575e25c` and `38e70a6`. `discovery_brief_carrying` fails to resolve at both refs, which is pre-existing.
- `docs_site/test_gen_lifecycle.py` gives 25 passed and 4 failed at both refs, the same failures as before.
- ROADMAP references no path, tracked or untracked. Its "2 rounds, 14 runs" matches the eval report ("# Round 2", "Across 14 runs"). The bullet has no issue link, which `check_roadmap_drift.parse_roadmap` explicitly tolerates.

## Regression Check Results

| Feature/Contract | Status | Notes |
|---|---|---|
| Pinned orchestrator sections | Pass | Hashes identical across the delta |
| `render_tiers.py --check` | Pass | exit 0 at `38e70a6` |
| `gen_catalog.py --check` | Pass (pre-existing) | `agents.md` stale at both refs |
| Stack-skill tests | Pass | 27 passed |
| Commit phase separation | Pass | `[fix]` x2, `[docs]`, `[test]`; one file per commit |
| Module gate | Pass | `orchestrator.md` net 0 lines (+1/-1); test file 655 < 800 |
| Scrub (home paths, private names, secrets) | Pass | Added-lines grep clean |
| Repo memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | No recorded failure mode reintroduced. The roadmap-drift note does not apply, because no label or link was added. |

## Recommendations

1. (MINOR, cheap, before merge if possible) Probe the four config keys into the addendum, mark
   them IGNORED, and fix the "Most … / One is silent" sentences.
2. (INFO) Record the stack-skill marker deferral in the ROADMAP pilot bullet.
3. (INFO) Loosen the two phrase-bound tests, and soften the sync/async lifespan tension and
   the asgi-lifespan dependency note.

## Files Reviewed

At `38e70a6` (base `575e25c`): `skills/python-fastapi/SKILL.md`, `agents/orchestrator.md`,
`ROADMAP.md`, `tests/test_stack_skills.py`, `agents/_src/tiers.md.tmpl` (line lengths only),
`docs_site/gen_lifecycle.py` (`SECTION_ANCHORS`), `scripts/check_roadmap_drift.py`
(`parse_roadmap`). Untracked inputs: `.sisyphus/discovery/fastapi-stack-skill.md`,
`.sisyphus/plans/fastapi-stack-skill.md`, `.sisyphus/reports/fastapi-stack-skill-eval.md`,
the previous audit report. Memory: `~/.claude/memory/repo/nescio-ai/MEMORY.md`.
Probes ran in throwaway `mktemp -d` venvs (pydantic 2.14.4, fastapi 0.168.1, httpx2 2.18.1),
which were removed afterwards.
