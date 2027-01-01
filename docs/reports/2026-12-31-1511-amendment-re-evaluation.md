# QA Audit Report: Amendment Re-evaluation (case study 04, §4a–4e and §5)

**Date:** 2026-12-31
**Auditor:** Reviewer
**Scope:** branch `docs/eval-retry-amendment-learning`, `origin/main..HEAD` (46d9857, d879c9f, 904dd8d, e5b7aa2). The spec is §4 (4a–4e) and §5 of `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md`.
**Commit:** e5b7aa20d7e1669ee22a2668d25dd0446a252d36
**Tree:** 70f7cd3b9354d95bb7ea4b68568ba814766e0c90
**Verdict:** FAIL — 1 Major [VERIFIED]: 3 of the 9 new pins go red in any instance that has applied the shipped philosopher theme
**Severity Summary:** 0 Critical | 1 Major | 4 Minor | 4 Info

## Executive Summary

The charter text matches the spec almost word for word: 4a, 4b, 4c and 4d are all
present, and all 35 pinned phrases fail when removed (mutation-checked in a
scratch export). The blocking defect is in the tests. Three pins hard-code the
functional names `` `critic` `` and `` `planner` `` in orchestrator prose.
`apply_theme.py philosophers` rewrites those names, so the suite goes red in a
themed instance. The rest of `test_agent_definitions.py` stays green there,
because it resolves names through `_themed()`. The remaining findings are gaps
the spec itself carries: validator's charter does not back the new
"contradiction" rule, and PHASE 4 re-plans skip both the approval gate and the
two-round bound. None of them contradicts the critic's single-pass rule.

## Findings

### [MAJOR] New pins hard-code themed agent names and fail under the philosopher theme

**Category:** Regression
**File(s):** `tests/test_agent_definitions.py:3278`, `:3297`, `:3308`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`tests/` ships to instances (it is in `sync_from_upstream.FRAMEWORK_PATHS`).
`apply_theme.py` renames `critic`→`socrates` and `planner`→`plato` in every
cross-reference, orchestrator prose included. The file's own convention is to
resolve agent names through `_themed()`. Its docstring says: "These tests ship to
instances … an instance may have run ``apply_theme.py``. Asserting the
functional name there asserts this repo's own state rather than a property of
the framework." The new class uses `_themed` for the planner/critic *file paths*
but not for the names inside the orchestrator phrase pins.

**Evidence (at e5b7aa2):**
- `tests/test_agent_definitions.py:3278`: `        critic = text.index("red-team it with `critic`")`
- `tests/test_agent_definitions.py:3297`: `            "send that section back to `planner` to re-plan it as a whole",`
- `tests/test_agent_definitions.py:3308`: `            "`critic` on **the amended delta only**",`

I ran this in a `git archive HEAD` scratch export: `python scripts/apply_theme.py philosophers`, then
`python -m unittest tests.test_agent_definitions`:
```
ERROR: test_the_step_sits_between_the_critic_dispatch_and_the_delivery_check
FAIL: test_classification_sends_patch_on_patch_back_to_planner
FAIL: test_validator_rechecks_amendments_against_success_criteria
Ran 122 tests ... FAILED (failures=2, errors=1)
```
Only these three fail. Every pre-existing test in the file passes under the theme.

**Impact:** Any downstream instance that has applied the documented optional
theme gets a red `tests` run on its next upstream sync, and nothing in the
instance itself caused it.

**Reproduction Steps:**
1. `git archive HEAD | tar -x -C "$(mktemp -d)"`, then cd into that directory.
2. `python scripts/apply_theme.py philosophers`
3. `python -m unittest tests.test_agent_definitions.TestAmendmentReEvaluation`. Expected: OK. Actual: 2 failures and 1 error.

**Recommended Fix:** Build the three phrases with the themed name, e.g.
``f"send that section back to `{_themed('planner')}` to re-plan it as a whole"``,
``f"red-team it with `{_themed('critic')}`"`` and
``f"`{_themed('critic')}` on **the amended delta only**"``. Then add the
themed-run check above to the "prove it bites" routine for this class.

---

### [MINOR] Validator's charter does not support the re-check the step depends on

**Category:** Bug (spec defect)
**File(s):** `agents/validator.md:30`, `:43`, `:63`; `agents/orchestrator.md:308-310`; case study `:93`
**Confidence:** [INFERRED]
**Status:** New

**Description:** Step 3 tells validator that "an amendment that breaks one [a
Success Criterion] is a contradiction." Validator's charter does list "Plan
contradicts itself." as a REJECT ground (`validator.md:52`). However:
- it narrows checked contradictions to ones that make the plan *impossible*;
- it tells the validator to approve when in doubt;
- it rules approach quality out of scope;
- it never mentions Success Criteria or an Amendments log.

A resend with no key is perfectly buildable, which is exactly the kind of plan
validator is told to approve. The case study's premise that "contradiction is
already one of its REJECT grounds" is only half true. The redefinition lives
only in a dispatch-prompt sentence that the validator's system prompt partly
contradicts.

**Evidence (at e5b7aa2):**
- `agents/validator.md:30`: `**APPROVAL BIAS**: When in doubt, APPROVE. A plan that's 80% clear is good enough.`
- `agents/validator.md:43`: `- Missing info that would COMPLETELY STOP work. Contradictions making the plan impossible.`
- `agents/validator.md:63`: `- "The approach might be suboptimal" → NOT YOUR JOB`
- case study `:93`: ``| `validator`: contradiction is already one of its REJECT grounds. |``

**Impact (inferred):** The headline catch (benchmark C1) depends on how the
model weighs a user-turn instruction against its own charter. The result can be
OKAY on exactly the incident the step exists for. The 3-issue cap
(`validator.md:52-53`) also means that more than 3 broken criteria come out over
several rounds, and the bound allows only 2.

**Reproduction Steps:** Run benchmark C1 from §5 against the current validator
charter. Expected: REJECT, naming the missing key. Watch for: OKAY on grounds of
executability.

**Recommended Fix:** Add one line to `agents/validator.md` under "3. Critical
Blockers Only": "an amendment, or any task, that breaks a stated Success
Criterion is a self-contradiction and a REJECT ground". Pin it. Correct the
case-study row so it describes the charter as it is.

---

### [MINOR] Re-evaluation after approval (4b) skips the approval gate and has no bound

**Category:** Bug (spec defect, implemented faithfully)
**File(s):** `agents/orchestrator.md:567-570`, `:306-307`, `:356`
**Confidence:** [INFERRED]
**Status:** New

**Description:** Rule 5 runs "steps 1–4" after approval. Step 2 can "send that
section back to `planner` to re-plan it as a whole". After that re-plan, the plan
goes back to validator (step 3) and to the user only if the *goal* drifted (step
4). A re-plan of a design section mid-execution therefore never reaches the PHASE
3 gate. Step 5 (the bound) is also excluded, so repeated deviations across waves
have no convergence limit.

**Evidence (at e5b7aa2):**
- `agents/orchestrator.md:568-569`: `   interface guarantee is an amendment, not a finding to carry:** run steps 1–4` / `   of Amendment Re-evaluation (PHASE 3) on it before the next wave. Other`
- `agents/orchestrator.md:356`: `**GATE**: Wait for user approval. User may request changes.`

**Impact (inferred):** In the incident (delivery semantics re-planned) this would
change the design the user approved without the user seeing it. A deviation that
keeps recurring can loop wave after wave.

**Reproduction Steps:** Take a wave in which a builder's `<deviations>` changes a
guarantee twice in the same area. Expected: the user re-approves the re-planned
section. Actual per the charter: planner re-plans, validator re-checks, and
execution continues.

**Recommended Fix:** In rule 5, say "steps 1–5". Add that a design-class
amendment after approval goes back to the user with the Amendments log before
the next wave. Amend §4b to match.

---

### [MINOR] Step 3 names agents that may never have run; the cost note is wrong

**Category:** Maintainability (spec ambiguity)
**File(s):** `agents/orchestrator.md:297`, `:306`, `:311`, `:246`, `:268-269`; case study `:232-234`
**Confidence:** [VERIFIED]
**Status:** New

**Description:** The step fires on *any* amendment, "from `critic`, `validator` or
the user". That includes Trivial and Bug-fix plans, where critic is deliberately
skipped, and self-authored plans ("For simpler plans, create one yourself"),
where planner never ran. Step 3 then says to "re-dispatch `critic`", and step 2
says to "send that section back to `planner`", without saying whether critic's
firing rule or the self-authored path still applies. The case study's §7 cost
claim contradicts the trigger.

**Evidence (at e5b7aa2):**
- `agents/orchestrator.md:297`: ``amendment is folded into the plan — from `critic`, `validator` or the user — do``
- `agents/orchestrator.md:268-269`: `(fire on a sensitivity flag *even if the change is otherwise trivial*). Skip it for` / `Trivial and tested Bug-fix work with no sensitivity flag — don't tax simple work.`
- case study `:232-233`: `` `critic` pass per design amendment. That cost falls only on plans `critic` `` / `  already reviews (Mid-sized and larger, or flagged as sensitive), and is small`

**Impact:** The step either over-fires on simple work, which goes against
"don't tax simple work" and against §5's warning about over-firing, or a reader
resolves it differently on each run. The documented cost is understated.

**Recommended Fix:** Scope the step explicitly. Either restrict it to plans that
critic reviews, or state that on sub-threshold plans the step runs without
critic. Say who re-plans when the orchestrator wrote the plan. Fix §7 to match.

---

### [MINOR] "Record the old approach as rejected" has no home, and planner has no re-plan mode

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:307`; `agents/planner.md:112-120`, `:37`
**Confidence:** [VERIFIED]
**Status:** New

**Description:** Step 2 asks for the rejected approach to be recorded, but the
`## Amendments` entry template has no field for it, and the charter never says
who records it. Planner's charter defaults to INTERVIEW MODE. It has no
instruction for a section-scoped re-plan that keeps the existing Amendments log.

**Evidence (at e5b7aa2):**
- `agents/orchestrator.md:307`: `   it as a whole, and record the old approach as rejected, with the reason.`
- `agents/planner.md:120`: `  **Class**: local | design`. This is the last field in the entry, and there is no rejected-approach field.
- `agents/planner.md:37`: `## INTERVIEW MODE (DEFAULT)`

**Impact:** A re-dispatched planner may rewrite the plan and drop the log, which
is the artifact §4c says "makes drift visible across rounds". It may also start
interviewing the user again.

**Recommended Fix:** Add a `**Rejected approach**:` field (or a `### Rejected`
sub-list) to the template. Add a planner sentence: when re-planning a section,
preserve `## Amendments` and record the superseded approach there.

---

### [INFO] The critic's single-pass rule still holds (hazard 1 cleared)

**Category:** Maintainability
**File(s):** `agents/critic.md:40`, `agents/orchestrator.md:311`
**Confidence:** [VERIFIED]
**Status:** New

`agents/critic.md:40`: `- **SINGLE PASS**: you walk the lenses below exactly once, then stop. You do`.
The delta re-dispatch is a new invocation with a new input, and each invocation
is still one pass. The 4d self-check sits inside lens 8 of that same pass, so
nothing here contradicts the charter. One gap remains. The delta dispatch has no
template, whereas the existing critic dispatch (`:272-284`) carries the Discovery
Brief and Context. "the amended delta only" may strip the codebase context that
lens 8 ("Trace it in the code; name `file:line`") needs. Nothing tells critic not
to re-raise its round-1 challenges either. Suggested fix: add a short dispatch
block that has the Brief, the delta and the Amendments log, plus the line
"Do not repeat round-1 challenges".

---

### [INFO] The bound leaves round-2 local amendments unchecked, and "round" is undefined

**Category:** Bug (edge case)
**File(s):** `agents/orchestrator.md:317-319`
**Confidence:** [INFERRED]
**Status:** New

`:317-318`: `5. **Bound it.** Run at most 2 re-evaluation rounds. If round 2 still produces` / `   design amendments the plan is not converging: stop and take it to the user`.
Suppose round 2's validator re-check yields a contradiction whose fix is *local*.
That fix is folded in, but no third round can check it, and the plan is
presented with an amendment nobody re-checked. Suggested fix: say that the plan
is presented with any amendment still unchecked after round 2 flagged as such,
and define a round as one pass of steps 1–4 over the current set of amendments.

---

### [INFO] Plan presentation has no slot for the Amendments log

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:342-346`
**Confidence:** [VERIFIED]
**Status:** New

The template shows `### Plan Review [validator verdict …]` and `### Devil's Advocate`,
but nothing about amendments or re-evaluation rounds. At the gate, the user
approves without seeing the amendment history unless drift fired. The spec does
not require this. Consider adding `### Amendments [n logged; class; rounds run]`.

---

### [INFO] Pin coverage: all pins bite, but the ordering rule is unpinned; 4b's "one habit" is not realised

**Category:** Maintainability
**File(s):** `tests/test_agent_definitions.py:3256-3368`; `agents/orchestrator.md:321`, `:404-406`
**Confidence:** [VERIFIED]
**Status:** New

I mutation-checked all 35 pinned phrases one at a time in a scratch export, and
every one turns the class red. The "Classify before re-checking" sentence
(`:321`) is not pinned, although the spec calls it out ("The order matters").
The "Delivery guarantee" pin checks the whole template slice, not that the line
sits under `## Success Criteria`. §4b says the change "makes the Scope-Drift
Reflex and the amendment check one habit, not two". The Scope-Drift Reflex
(`:406`, "2+ steps removed") is unchanged, though, and step 4 uses a different
test ("a different or wider goal"). They are still two separately worded checks.

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| 4a | Step sits after the critic dispatch and before "Present the plan", with 5 steps (log, classify, re-check, intent, bound) | Met | `agents/orchestrator.md:294-322` (verbatim to the spec apart from light rewording) |
| 4a | Classify before re-checking (order rationale) | Met | `agents/orchestrator.md:321` |
| 4b | A design- or guarantee-changing deviation runs steps 1–4 before the next wave; other deviations go to DELIVER | Met | `agents/orchestrator.md:567-570` |
| 4c | `## Amendments` section, empty at first, with source/reason/tasks/criteria/class | Met | `agents/planner.md:112-120` |
| 4c | Optional delivery-guarantee line under Success Criteria | Met | `agents/planner.md:109-110` |
| 4d | Lens 8 self-check of the Suggested resolution, single pass kept | Met | `agents/critic.md:87-90`; Codex mirror `harnesses/codex/agents/critic.toml` regenerated (`gen_codex_agents.py --check` rc=0) |
| 4e | A phrase pin per change, each proven to bite | Partial | 9 pins; all 35 phrases bite under the functional theme; 3 pins fail under the philosopher theme (Major above) |
| §5 | Benchmark cases documented for later; not run | Met (as specified) | case study `:186-210`; §7 `:228-230` says it was not run |
| — | README index row | Met | `docs/case-studies/agent-evaluation/README.md` |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Critic SINGLE PASS / ≤5 challenges | Pass | One pass per invocation; the delta dispatch is a separate invocation |
| Critic firing conditions (`orchestrator.md:264-269`) | Warning | The step does not say whether "re-dispatch critic" applies to sub-threshold plans (Minor) |
| Validator APPROVAL BIAS / 3-issue cap | Warning | Not edited; the new instruction leans on a narrower REJECT ground (Minor) |
| Rule 5 "Do not act on them now" | Pass | The carve-out is explicit and bolded, and reads as an exception, not a contradiction |
| PHASE 3 approval gate | Warning | Post-approval re-plan bypasses it (Minor) |
| Rule 4 Inverted pin / Deferred red handling | Pass | Still handled first by rule 4; no conflicting instruction |
| Theme portability of `tests/` | Fail | 3 new pins red under `apply_theme.py philosophers` (Major) |
| Codex mirror freshness | Pass | `gen_codex_agents.py --check` rc=0; orchestrator and planner are not mirrored |
| Case-study relative links | Pass | ADR 0001, refusal-transfer spec, CONVENTIONS "Concept notes", case study 02 and README all resolve |
| Secrets / private names / bare `#N` | Pass | `scrub_check.py`: clean; no private repo names in the diff; no `#<digits>` in the diff or in commit messages |
| Brain memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | No recorded failure mode reintroduced; no `adr/` directory there |

## Recommendations

1. (Major, blocking) Make the three orchestrator phrase pins theme-aware with `_themed('critic')` / `_themed('planner')`, and re-run the class after `apply_theme.py philosophers` in a scratch export.
2. Add the Success-Criteria contradiction rule to `agents/validator.md` itself, pin it, and correct case study row `:93`.
3. In PHASE 4 rule 5, apply step 5 and send design-class re-plans back to the user before the next wave. Update §4b.
4. Scope the step for sub-critic-threshold and self-authored plans, and fix the §7 cost claim.
5. Give "rejected approach" a template field, and give planner a re-plan instruction that preserves `## Amendments`.
6. Optional: a delta-critic dispatch template, a definition of "round", an Amendments slot in the plan presentation, and a pin for "Classify before re-checking".

## Files Reviewed

- `agents/orchestrator.md` (PHASE 3 in full; PHASE 4 Execution Rules, Scope-Drift Reflex, After Each Task; Discovery Brief rules)
- `agents/planner.md` (full)
- `agents/critic.md` (full)
- `agents/validator.md` (full)
- `agents/builder.md` (`<deviations>` contract, by grep)
- `harnesses/codex/agents/critic.toml` (diff; generator `--check`)
- `tests/test_agent_definitions.py` (new class; `_themed`, `_flat`, `_heading_section` helpers)
- `scripts/_crew_common.py` (`PAIRS`), `scripts/apply_theme.py` (header)
- `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (full), `README.md` (diff)
- `~/.claude/memory/repo/nescio-ai/` (MEMORY.md index, readiness.md)
