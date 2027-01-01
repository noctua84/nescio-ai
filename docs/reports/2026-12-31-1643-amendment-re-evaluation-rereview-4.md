# QA Audit Report: Amendment Re-evaluation, fourth re-review (design-amendment critic pin, case study §7 cost)

**Date:** 2026-12-31
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-31-1638-amendment-re-evaluation-rereview-3.md` (prior Commit 07503e2, PASS_WITH_FINDINGS). The delta is `07503e2..9c8de0a`. Commit 9c8de0a only adds that report. The substantive change is a2f16a0, which touches `tests/test_agent_definitions.py` (one pin) and `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (§7 Cost bullet, a reflow in §4b). No charter changed.
**Commit:** 9c8de0a2e094b14f31b1f9581bc8578646ceb36f
**Tree:** a0caf6a031c3e2b592cf1263de44ffc9a1b17216
**Verdict:** PASS — the prior Minor is fixed; no Critical, Major or Minor findings
**Severity Summary:** 0 Critical | 0 Major | 0 Minor | 1 Info

## Executive Summary

a2f16a0 fixes the prior Minor. The new pin fails when the design-amendment
trigger is deleted from step 3, and it passes under the philosopher theme. The
rewritten §7 Cost bullet states both delta-`critic` triggers as step 3 does. Its
"Known limit" sentence matches the step 3 text: a never-critic'd plan is not
re-triaged. The §4b change is a reflow only, with no word changes. CI on
9c8de0a is green apart from the pending `Claude Code Review / review` job. One
Info item: the bullet's "one `validator` pass" is the cost per round, not the
worst case.

## Status of prior findings

| Prior finding | Severity | Status | Evidence at 9c8de0a |
|---|---|---|---|
| The design-amendment trigger has no pin | Minor | **Fixed** [VERIFIED] | `tests/test_agent_definitions.py:3311`: `            f"a design amendment on a plan `{_themed('critic')}` already reviewed",`. Mutation: in a `git archive HEAD` scratch copy, I replaced `, whatever its class,\n   or when it is a design amendment on a plan `critic` already reviewed.` with `, whatever its class.` in `agents/orchestrator.md`. Result: `1 failed, 12 passed`; the failure is `test_validator_rechecks_amendments_against_success_criteria` at `:3315`. The unmutated copy gives `13 passed`. |
| Info: a design amendment can grow a Trivial or Bug-fix plan into a critic-firing class without re-triage | Info | **Open, now documented** [VERIFIED] | The prior report offered two fixes: amend the charter, or record the gap in §7 as a known limit. a2f16a0 records it, at case study `:253-255`: `Known limit: an amendment that grows a` / `Trivial or Bug-fix plan into a class that would fire `critic` is not` / `re-triaged.` |

## Findings

### [INFO] §7 says "one `validator` pass", but step 5 allows two rounds

**Category:** Maintainability
**File(s):** `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md:249-250`; `agents/orchestrator.md:325`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The bullet now states "the full cost", but it gives the cost of one round.
Step 5 allows up to two re-evaluation rounds, and step 3 runs in each one.
PHASE 4 rule 5 also runs steps 1–5 again on each post-approval amendment. So
one amended plan can pay two `validator` passes, plus up to two delta-`critic`
passes, before it is presented. The old wording ("adds one `validator` pass per
amended plan") had the same gap, so this is not a regression.

**Evidence:**
- Case study `:249-250`: `- **Cost.** The step fires on any amendment, so every amended plan pays one` / `  `validator` pass.`
- `agents/orchestrator.md:325`: `5. **Bound it.** Run at most 2 re-evaluation rounds. If round 2 still produces`

**Impact:** Small. A reader could underestimate the worst-case cost by a factor
of two. The bullet already says the cost is not measured.

**Reproduction Steps:** Not applicable (documentation wording).

**Recommended Fix (optional):** Write "pays one `validator` pass per round (at
most 2)", or leave it as is.

---

## §7 against step 3 of `agents/orchestrator.md`

| §7 claim (`:249-255`) | Step 3 (`agents/orchestrator.md:310-319`) | Match |
|---|---|---|
| `every amended plan pays one` `validator` pass | `:310` `3. **Re-check it.** Re-dispatch `validator` on the amended plan with one added` (no condition) | Yes (per round; see Info) |
| delta `critic` for `any amendment that carries a sensitivity flag, whatever its class` | `:315` `challenges, when the amendment carries a sensitivity flag, whatever its class,` | Yes |
| `and for a design amendment on a plan `critic` already reviewed` | `:316` `or when it is a design amendment on a plan `critic` already reviewed. If` | Yes, word for word |
| Known limit: a Trivial or Bug-fix plan grown into a critic-firing class is not re-triaged | `:317-319` `critic` was not fired for this plan (Trivial or Bug-fix, no sensitivity` / `flag), the `validator` re-check alone suffices for any amendment without a` / `sensitivity flag.` Neither the charter nor the case study contains "re-triage" except this sentence (grep). | Yes. The limit is accurate. |

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Resolve the prior Minor | Pin fails when the clause is deleted | Met | Mutation above: `1 failed, 12 passed` |
| Pin is theme-safe | Passes under the philosopher theme | Met | In a fresh scratch copy, after `apply_theme.py philosophers` (`14 file(s) had refs updated`), `agents/orchestrator.md:316` reads `` or when it is a design amendment on a plan `socrates` already reviewed. If ``. `-k AmendmentReEvaluation` gives `13 passed`. |
| §7 matches step 3 | Cost and known limit agree with the charter | Met | Table above |
| Reflow only elsewhere | No word changes outside §7 | Met | `git diff 07503e2..a2f16a0 --word-diff=plain` shows changed words only in the §7 Cost bullet |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| `TestAmendmentReEvaluation` at HEAD | Pass | `13 passed, 113 deselected` (scratch copy, functional theme) |
| Philosopher theme | Pass | `13 passed` after `apply_theme.py philosophers` |
| CI, PR 312 at 9c8de0a | Pass | `tests`, `lint`, `lockfile`, `module-gate`, `scrub`, CodeQL, GitGuardian and Socket pass. `Claude Code Review / review` is pending; the others are skipping. |
| Charter unchanged | Pass | a2f16a0 touches only the test file and case study 04 (`--stat`) |
| Brain memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | None of its notes cover charter pins or amendment handling, so none applies to this delta. |

## Recommendations

1. (Info, optional) Say "per round (at most 2)" in the §7 Cost bullet.

## Files Reviewed

- `tests/test_agent_definitions.py` (`TestAmendmentReEvaluation`, `_themed`)
- `agents/orchestrator.md` (PHASE 3 Amendment Re-evaluation, `:294-330`)
- `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (§4b quote, §7)
- `docs/reports/2026-12-31-1638-amendment-re-evaluation-rereview-3.md`
- `scripts/_crew_common.py` (`themed_name`), `scripts/apply_theme.py` (usage only)
