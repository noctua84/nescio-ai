# QA Audit Report: Amendment Re-evaluation, second re-review (rule 5 re-approval trigger)

**Date:** 2026-12-31
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-31-1541-amendment-re-evaluation-rereview.md` (prior Commit 9ecc9cf). The delta is `6bf9ef5..b6badd4` (commit b6badd4: `agents/orchestrator.md`, `tests/test_agent_definitions.py`, case study 04 §4b). Commit 6bf9ef5 only added the two QA reports. The prior report had no Critical or Major findings. Its one Minor is re-checked here.
**Commit:** b6badd417f87163aad24beb7f64a2681eed368fa
**Tree:** 2e6409c7b4c1f3857a05430b454899f7a866f2cc
**Verdict:** PASS — the prior Minor is fixed; no new Critical, Major or Minor findings (2 new Info)
**Severity Summary:** 0 Critical | 0 Major | 0 Minor | 2 Info

## Executive Summary

The fix adopts the prior recommendation word for word. After approval, every
amendment classified *design* now goes back to the user before the next wave,
not only one that was re-planned. That closes the open Minor. The new pin fails
when the old wording is restored. It contains no agent name, so it is
theme-safe. The test class passes under the philosopher theme. The new sentence
does not contradict PHASE 3 steps 2 or 5, or "Other deviations stay on the list
for DELIVER".

The builder asked about the reduced relative clause. It is grammatical and it
has only one reading, so it is not a defect; it is filed as Info. A second Info
records a narrower gap that remains: the gate now depends on how step 2
classifies the amendment.

## Status of prior findings

| Prior finding | Severity | Status | Evidence at b6badd4 |
|---|---|---|---|
| A first design-class deviation after approval reaches execution without the user seeing it | Minor | **Fixed** [VERIFIED] | `agents/orchestrator.md:580-583`: `of Amendment Re-evaluation (PHASE 3) on it before the next wave. Any` / `amendment step 2 classifies *design* returns to the user for re-approval` / `before the next wave (with the re-planned section, if step 2 sent one back),` / `and the 2-round bound applies there too.` The trigger no longer depends on a re-plan. Case study `:144`: `next wave. Any design-class amendment returns to the user for re-approval before` matches. |
| Info items (sensitivity-flag asymmetry, self-authored plan has no `## Amendments`, "round" undefined, module-gate ack, validator framing) | Info | **Open**, not in this delta's scope | Lines `:300`, `:312-317`, `:323` are unchanged by b6badd4 (`git diff 6bf9ef5..HEAD` touches only `:577-583` of the charter). |

## Findings

### [INFO] The reduced relative clause is grammatical and has one reading: a readability nit, not a defect

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:580-581`; `tests/test_agent_definitions.py:3359`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`Any amendment step 2 classifies *design* returns to the user for re-approval`
parses as [Any amendment (that) step 2 classifies *design*] [returns to the
user]. English allows dropping "that" before a relative clause that has its own
subject ("step 2"). No second parse produces a grammatical sentence with a
different meaning. A reader may stumble briefly on "amendment step 2" as a
compound noun, but "returns" has no other subject, so the reader recovers. There
is also a small slip: "classify X as Y" wants the "as" that is missing here. The
case study's wording, `Any design-class amendment returns to the user`, says the
same thing without either problem.

The pin at `tests/test_agent_definitions.py:3359` pins the awkward form
character for character
(`"Any amendment step 2 classifies *design* returns to the user for re-approval",`),
so any rewording must update the pin too.

**Impact:** None on behaviour. It costs some readability in an always-loaded
charter.

**Recommended Fix (optional):** Reword to "Every such amendment" (see the next
Info, which also closes the classification gap), or to "Any amendment that step
2 classifies as *design*". Update the pin in the same commit.

---

### [INFO] After approval, the user gate now depends on step 2's local/design call

**Category:** Bug (spec edge case)
**File(s):** `agents/orchestrator.md:303-304`, `:578-584`; `agents/planner.md:109`
**Confidence:** [INFERRED]
**Status:** New. This is what remains of the prior Minor's impact scenario. The titled gap itself is fixed.

**Description:**
Rule 5's trigger is a deviation that "changes a task's design or an interface
guarantee". Rule 5 then sends that deviation through step 2, which can classify
it *local*. Step 2's test for *design* is "part of the plan was wrong, not
merely incomplete". Planner's delivery-guarantee line is optional. A plan that
says nothing about a guarantee is "incomplete", not "wrong", so a strict reading
classifies the prior report's reproduction case as *local*. That case is a
builder that switches an interface from at-most-once to at-least-once on a plan
with no guarantee line. A local amendment does not go back to the user. It is
also not on the DELIVER list, because rule 5 calls it "an amendment, not a
finding to carry". It therefore reaches the next wave without the user seeing
it, which contradicts the case study's stated reason for the rule, "a design
change must not reach execution unseen".

**Evidence (at b6badd4):**
- `agents/orchestrator.md:303-304`: `2. **Classify it** *local* or *design*. A design amendment shows part of the plan` / `   was wrong, not merely incomplete. The patch-on-patch signal is a second`
- `agents/orchestrator.md:578-579`: `   do not drop them either. **A deviation that changes a task's design or an` / `   interface guarantee is an amendment, not a finding to carry:** run steps 1–5`
- `agents/planner.md:109`: `- Delivery guarantee (optional, for any cross-process message or write):`
- case study `:146`: `2-round bound applies there too: a design change must not reach execution`

**Impact (inferred):** The gap is much narrower than before. The orchestrator now
has to classify a deviation that changes a guarantee as *local*, and the
classification is a judgement call that most readings would make *design*. The
headline incident is still caught: `validator` rejects it, and the fix becomes
patch-on-patch. This is why it is Info, not Minor.

**Reproduction Steps:**
1. Take an approved plan with no delivery-guarantee line.
2. A wave-1 builder reports a `<deviations>` entry that changes an interface from
   at-most-once to at-least-once.
3. The orchestrator classifies it *local*, because the plan was silent, not
   wrong. `validator` finds no broken criterion. Wave 2 runs.
4. Expected (case study §4b rationale): the user sees the change. Actual: it is
   in the `## Amendments` log only.

**Recommended Fix (optional):** In rule 5, replace "Any amendment step 2
classifies *design*" with "Every such amendment". Every deviation that reaches
this branch has already passed the "changes a task's design or an interface
guarantee" filter. This also removes the reduced relative clause. A lighter
alternative is to put rule-5 amendments classified *local* on the DELIVER list.

---

## Plan Conformance

The spec is case study §4b at b6badd4.

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Prior Minor fix | Every post-approval design-class amendment returns to the user before the next wave | Met | `orchestrator.md:580-582` (quoted above) |
| Spec alignment | Case study §4b states the same rule | Met | case study `:144-145`: `Any design-class amendment returns to the user for re-approval before` / `the next wave, with the re-planned section if step 2 sent one back, and step 5's`. No stale copy of the old wording remains outside `docs/reports/` (repo-wide grep for "re-planned section", "sends a section back", "re-approval"). |
| Pin | New phrase pinned, bites, theme-safe | Met | `tests/test_agent_definitions.py:3359`. Mutation in a philosopher-themed scratch export: restoring the 9ecc9cf wording turns the test RED on the new phrase; deleting the sentence turns it RED on `returns to the user for re-approval before the next wave`; unmutated: 126 OK. The phrase contains no name from `_crew_common.PAIRS`. |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| PHASE 3 step 2 (re-plan to author) | Pass | Rule 5 defers to step 2 ("if step 2 sent one back") and does not redefine it. |
| PHASE 3 step 5 (2-round bound) | Pass | "the 2-round bound applies there too" is unchanged. Per-amendment re-approval makes step 5's escalate-to-user exit partly redundant after approval, but does not contradict it. |
| "Other deviations stay on the list for DELIVER" | Pass | "Other" still means deviations that change neither a design nor a guarantee. The rule-5 amendments classified *local* fall into neither bucket, as before (Info above). |
| "Before the next wave" when the deviation comes from the last `[impl]` wave | Pass | The `[test]` phase is itself called a wave (`:626`: ``When a `test-writer` agent has committed a `[test]` wave, verify before``), so a next wave exists. |
| GATE / TURN TERMINATION | Pass | `:663` `**GATE**: After each wave, brief the user.` and the turn ending "Progress update + "Continue with next wave?"" both fit a re-approval stop. |
| Theme portability | Pass | `apply_theme.py philosophers` ("14 file(s) had refs updated") in a scratch export: `test_agent_definitions` Ran 126 tests, OK. |
| Full suite | Pass (CI) | Locally the run did not finish. In a `git archive` export it stalled near the end, after more than 15 minutes with no summary line. In the checkout, `timeout 900` cut it off. Neither run printed a failure. GitHub Actions for b6badd4 report `tests: success` (both runs), `module-gate: success`, `scrub: success` (`gh run list --commit b6badd4…`). The delta adds one pin phrase and changes prose only. |
| Module gate / Codex mirror / scrub | Pass | `module_gate.py --base origin/main`: `agents/orchestrator.md  [small]  1035 -> 1082 lines (+47 net, tripwire 600, growth limit +150)`, "over tripwire, small change: no verdict needed". `gen_codex_agents.py --check` rc=0. `scrub_check.py`: `scrub: clean (baseline + no custom terms).` |
| Bare `#N` | Pass | None in the b6badd4 message or in the added lines. |
| Brain memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | The delta reintroduces no recorded failure mode. The prior notes still apply: put the module-gate ack in the PR body, and squash-merge. |

## Recommendations

1. (Info, optional) Change "Any amendment step 2 classifies *design*" to "Every
   such amendment", and update the pin. One edit clears both Infos.
2. Carried over: put the `Module-check:` line in the PR body, and squash-merge.

Nothing here blocks the branch.

## Files Reviewed

- `agents/orchestrator.md` (PHASE 3 Amendment Re-evaluation `:294-328`; PHASE 4 After Each Task rule 5 `:575-584`; Test Phase Dispatch; GATE `:663`; TURN TERMINATION)
- `agents/planner.md` (`:109`, `:119`)
- `tests/test_agent_definitions.py` (`TestAmendmentReEvaluation`, `_flat`)
- `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (§4a, §4b)
- Prior report `docs/reports/2026-12-31-1541-amendment-re-evaluation-rereview.md`
- `~/.claude/memory/repo/nescio-ai/` (index)
