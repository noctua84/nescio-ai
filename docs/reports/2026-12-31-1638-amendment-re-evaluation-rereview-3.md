# QA Audit Report: Amendment Re-evaluation, third re-review (sensitivity-flag delta critic, rule 5 re-approval)

**Date:** 2026-12-31
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-31-1603-amendment-re-evaluation-rereview-2.md` (prior Commit b6badd4, PASS). The delta is `b6badd4..07503e2`. Commit 07503e2 only adds that report. The substantive change is b1cab0c, which touches `agents/orchestrator.md` (PHASE 3 Amendment Re-evaluation step 3, PHASE 4 After Each Task rule 5), `tests/test_agent_definitions.py` (`TestAmendmentReEvaluation`), and case study 04 (§4a, §4b, §7).
**Commit:** 07503e269e8a895381b73b448965d6dcb7404b73
**Tree:** c404f177ce1a2f872a2c062f67386c99a65ee17c
**Verdict:** PASS_WITH_FINDINGS — 1 Minor (a rewritten trigger clause is unpinned); no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 1 Minor | 3 Info

## Executive Summary

b1cab0c does what it says. Step 3 now fires the delta `critic` on any amendment
that carries a sensitivity flag, whatever its class, and on a design amendment to
a plan `critic` already reviewed. That removes the asymmetry the PR comment
flagged. Rule 5 now sends every design- or guarantee-changing deviation back to
the user without depending on step 2's class, which closes both Info items from
the prior report. Step 3 does not contradict itself, step 3 and rule 5 agree, and
the case-study quote matches the charter word for word (whitespace-normalised).
The two changed pins fail when the b6badd4 wording is restored, and they pass
under the philosopher theme. One gap remains. The design-amendment trigger was
rewritten in this commit but has no pin: deleting it leaves the suite green.
Case study 04 §4e requires that every pin be proven to bite, so this is a Minor.
The builder's validator-only choice for a never-critic'd plan is correct, and
behaviour there is unchanged from b6badd4 (Info 1).

## Status of prior findings

| Prior finding | Severity | Status | Evidence at 07503e2 |
|---|---|---|---|
| Rereview-2 Info: reduced relative clause in rule 5 (`Any amendment step 2 classifies *design* returns…`) | Info | **Fixed** [VERIFIED] | `agents/orchestrator.md:582-583`: `of Amendment Re-evaluation (PHASE 3) on it before the next wave. Every such` / `amendment returns to the user for re-approval before the next wave (with the` |
| Rereview-2 Info: the post-approval gate depends on how step 2 classifies the amendment | Info | **Fixed** [VERIFIED] | Same lines. The antecedent of "such" is `:580-581`, `**A deviation that changes a task's design or an` / `interface guarantee is an amendment`, not step 2's class. |
| First-report Info: a sensitivity flag on a local amendment re-fired `critic` only if `critic` had never run (asymmetric) | Info | **Fixed** [VERIFIED] | `agents/orchestrator.md:315`: `challenges, when the amendment carries a sensitivity flag, whatever its class,` |
| Other earlier Info items (self-authored plan has no `## Amendments`, "round" undefined, module-gate ack, validator framing) | Info | **Open**, outside this delta | b1cab0c changes only `:309-319` and `:579-585` of the charter. |

No prior Critical or Major findings existed.

## Findings

### [MINOR] The design-amendment trigger for the delta critic was rewritten but has no pin, so deleting it keeps the suite green

**Category:** Regression
**File(s):** `agents/orchestrator.md:316`; `tests/test_agent_definitions.py:3304-3322`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
b1cab0c moved the design-amendment condition out of a leading clause
(`For design amendments, also re-dispatch critic`) into a trailing disjunct:
`or when it is a design amendment on a plan `critic` already reviewed.`. Neither
the old form nor the new form is pinned. The re-check test pins only
`` `critic` on **the amended delta only** `` and the delta-only instructions. The
no-critic test pins the sensitivity clause. Nothing pins the second disjunct,
which is half of the delta-critic trigger. It is also the condition the change
study is built around: a design amendment on a reviewed plan gets a scoped red
team.

**Evidence:**
- `agents/orchestrator.md:316` at 07503e2: `   or when it is a design amendment on a plan `critic` already reviewed. If`
- `tests/test_agent_definitions.py:3310`: `            f"`{_themed('critic')}` on **the amended delta only**",`
- `tests/test_agent_definitions.py:3321-3322`: `            "carries a sensitivity flag, whatever its class",` / `            "for any amendment without a sensitivity flag",`
- Case study 04 §4e, `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md:188-190`: `Each change needs a phrase-pin in `tests/test_agent_definitions.py`. Per` … `"prove it bites" check: delete the sentence and confirm the pin goes red.`
- Mutation run in a `git archive HEAD` scratch copy. I replaced `, whatever its class,\n   or when it is a design amendment on a plan `critic` already reviewed.` with `, whatever its class.`. Result: `13 passed, 113 deselected`.

**Impact:**
A later edit could drop the design-amendment trigger and nothing would catch it.
After that edit, a design amendment to a Mid-sized, Build-from-scratch or
Architecture plan would get the `validator` alone: the flaw that case study 04
documents. This gap predates b1cab0c, because the old `For design amendments`
clause was not pinned either. But b1cab0c rewrote the clause and pinned only the
other half of the disjunction.

**Reproduction Steps:**
1. `git archive HEAD | tar -x -C "$(mktemp -d)"` and `cd` into the new directory.
2. In `agents/orchestrator.md`, delete `or when it is a design amendment on a plan `critic` already reviewed` (keep the sentence grammatical).
3. Run `python -m pytest tests/test_agent_definitions.py -q -k AmendmentReEvaluation`.
4. Expected: a failure. Actual: 13 passed.

**Recommended Fix:**
Add a theme-safe phrase to `test_validator_rechecks_amendments_against_success_criteria`
(or a new test named for the trigger). An example:
`f"a design amendment on a plan `{_themed('critic')}` already reviewed"`. Then
repeat the deletion above and confirm it goes red.

---

### [INFO] Builder's flagged point: validator-only for a design amendment on a never-critic'd Trivial or Bug-fix plan is right and unchanged; one pre-existing edge remains

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:265-269`, `:316-319`
**Confidence:** [VERIFIED] (unchanged behaviour); [INFERRED] (the edge)
**Status:** New

**Description:**
The builder's choice is right, for three reasons.

1. It matches the PHASE 3 firing rule. That rule fires `critic` on triage class
   or a sensitivity flag, never on "the plan was wrong". See `:265`, `when the TRIAGE class is **Mid-sized**, **Build-from-scratch**, or **Architecture**,`, and `:269`, `Trivial and tested Bug-fix work with no sensitivity flag — don't tax simple work.`.
2. It is not a behaviour change. At b6badd4 the never-critic'd exception already
   overrode the design trigger: `If critic was not fired for this plan (Trivial or Bug-fix, no sensitivity flag), the validator re-check alone suffices, unless the amendment itself carries a sensitivity flag`.
3. A human still sees the amendment. In PHASE 3 the amended plan is presented
   for approval. In PHASE 4, rule 5 now returns every such amendment to the user.
   Step 4's intent check names any widening.

The remaining edge is pre-existing. A design amendment can grow a Trivial or
Bug-fix plan into Mid-sized work, for example when a re-planned section turns out
to be a new subsystem. Step 3's parenthetical
(`(Trivial or Bug-fix, no sensitivity flag)`, `:317-318`) reads as the reason
`critic` was skipped, not as a condition re-tested on the amended plan. Nothing
says to re-triage. Under the class rule at `:265`, `critic` would have fired on
the amended plan, but here it does not.

**Impact:** Small. The intent check and the user re-approval are backstops.

**Recommended Fix (optional):** Add one clause to step 3: "unless the amended plan
now falls in a class that fires `critic`". Or leave it and record it in case
study 04 §7 as a known limit.

---

### [INFO] Case study 04 §7 omits the cost case b1cab0c introduces, and §4b has a ragged reflow

**Category:** Maintainability
**File(s):** `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md:249-254`, `:145-149`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
§7 "Cost" lists two cases: a plan with no `critic` run, and a design amendment on
a reviewed plan. The case b1cab0c adds is a *local* amendment that carries a
sensitivity flag on a reviewed plan, which now costs a scoped `critic` pass. §7
does not list it. Lines `:250-253`: `amended plan. A plan with no `critic` run pays only that pass, unless the` / `amendment carries a sensitivity flag, whatever its class: that fires the delta` / `` `critic`. A design amendment on a plan `critic` already reviewed adds one `` /
`scoped `critic` pass. That is small next to`.

Separately, the reflow left short lines at `:148` (`there too: a design change must not reach execution`) and `:253` (`scoped `critic` pass. That is small next to`). The §4b appositive, `Every such amendment, one from a design- or guarantee-changing deviation,` (`:145-146`), is correct but redundant: its antecedent at `:143-144` already says this.

**Impact:** The cost line under-states the change by one case, and the prose is
rougher than it needs to be. No effect on behaviour.

**Recommended Fix:** Rewrite the cost line along these lines: "Any amendment
with a sensitivity flag, and any design amendment on a plan `critic` reviewed,
adds one scoped `critic` pass." Then reflow the paragraph.

---

### [INFO] Step 3's critic condition trails a long instruction list; the local, no-flag, reviewed-plan case is implicit

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:313-319`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`Re-dispatch `critic` on **the amended delta only**, with the Amendments log, the Discovery Brief digest, and an instruction not to repeat round-1 challenges, when the amendment carries a sensitivity flag, whatever its class, or when it is a design amendment on a plan `critic` already reviewed.`
The condition comes after three dispatch details. A reader can briefly attach
"when…" to "round-1 challenges". The only reading that yields a grammatical
sentence is the right one, so the wording is not ambiguous. I enumerated every
case: amendment {local, design} × flag {yes, no} × critic {ran, never ran}. The
two sentences are consistent. For a never-critic'd plan they are exact
complements: `critic` fires if and only if the amendment has a flag. For one
case, a local amendment with no flag on a reviewed plan, the text gives the
outcome (`validator` only) by omission and never states it. The b6badd4 wording
did the same with "For design amendments, also", so nothing regressed.

**Impact:** Readability only, in an always-loaded charter.

**Recommended Fix (optional):** Lead with the condition: "When the amendment
carries a sensitivity flag, whatever its class, or is a design amendment on a
plan `critic` already reviewed, also re-dispatch `critic` on…". If you do, the
pins at `:3321` must change too.

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Step 3: sensitivity flag fires the delta `critic` whatever its class | Symmetric across reviewed and never-reviewed plans | Met | `orchestrator.md:315` `challenges, when the amendment carries a sensitivity flag, whatever its class,` |
| Step 3: design amendment on a reviewed plan fires the delta `critic` | Stated | Met (unpinned; see Minor) | `orchestrator.md:316` |
| Step 3: never-critic'd plan, no flag, gets `validator` only | Stated, no contradiction | Met | `orchestrator.md:317-319` |
| Rule 5: re-approval independent of step 2's class | Stated | Met | `orchestrator.md:582-583` |
| Case study §4a, §4b and §7 match | Text agrees | Met (§7 incomplete; see Info 2) | §4a step 3 equals charter step 3 after whitespace normalisation (scripted comparison: `True`) |
| Changed pins bite and are theme-safe | Fail on old text; pass under philosopher theme | Met | Mutation A (step 3 reverted to b6badd4) gives 1 failed at `:3324`. Mutation B (rule 5 reverted) gives 1 failed at `:3364`. Mutation D (sensitivity trigger removed) gives 1 failed. After `apply_theme.py philosophers` in the scratch copy, the class passes 13/13, and the step reads `` Re-dispatch `socrates` on ``. |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| `TestAmendmentReEvaluation` at HEAD (local, targeted) | Pass | 13 passed |
| GitHub Actions for PR 312 at 07503e2 | Pass | `tests`, `lint`, `module-gate`, `scrub`, `lockfile`, CodeQL and GitGuardian all pass. `Claude Code Review / review` is pending, and that check is advisory. |
| Theme safety | Pass | The new pins contain no agent names. The philosopher-themed run passes. |
| PHASE 3 critic-firing rule (`:265-269`) | Pass | Unchanged, and consistent with step 3 |
| Other references to the changed rules | Pass | `grep` finds no other copies in `agents/`, `skills/`, `harnesses/` or the case-study README |
| Module tripwire | Pass | `orchestrator.md` is 1083 lines, already over 600. This delta adds 2 net lines, and the module-gate check passes. |
| Brain memory, `~/.claude/memory/repo/nescio-ai/` | Pass | No note on charter-wording failure modes. `pure-move-claims-need-content-proof.md` is adjacent; I checked content, not line counts. |

## Recommendations

1. (Minor) Pin `a design amendment on a plan `{_themed('critic')}` already reviewed` and prove it bites.
2. (Info, optional) Add a re-triage clause for design amendments that lift a never-critic'd plan's class, or record it as a known limit in §7.
3. (Info) Add the case of a sensitivity-flagged amendment on a reviewed plan to the §7 cost line, and reflow §4b and §7.
4. (Info, optional) Put the condition first in step 3's second sentence.

## Files Reviewed

- `agents/orchestrator.md` (`:255-330`, `:565-590`)
- `tests/test_agent_definitions.py` (`:185-215`, `:1960-1985`, `:3290-3375`)
- `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (§4a, §4b, §4e, §5, §7)
- `docs/reports/2026-12-31-1603-amendment-re-evaluation-rereview-2.md`
- `scripts/apply_theme.py` (usage only)
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`
- `git diff b6badd4..b1cab0c`; `gh pr checks 312`
