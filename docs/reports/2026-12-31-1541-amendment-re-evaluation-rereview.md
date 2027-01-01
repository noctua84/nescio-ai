# QA Audit Report: Amendment Re-evaluation, re-review after the fix commit

**Date:** 2026-12-31
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-31-1511-amendment-re-evaluation.md` (prior Commit e5b7aa2). This covers the fix commit `e5b7aa2..9ecc9cf` plus every prior finding. The spec is §4 of `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md`.
**Commit:** 9ecc9cfb4dc18c6fb01b1e556b24ef96c264377e
**Tree:** 50cc913d08a7add44e5b7944a9f662be2c7b0e65
**Verdict:** PASS_WITH_FINDINGS — the prior Major and all four prior Minors are fixed; 1 new Minor (a single post-approval design amendment can still reach execution without the user seeing it)
**Severity Summary:** 0 Critical | 0 Major | 1 Minor | 5 Info

## Executive Summary

The fix commit resolves the blocking Major. All 126 tests in
`test_agent_definitions` pass in a scratch export that has run
`apply_theme.py philosophers`. All four prior Minors are fixed as described, and
each fix has a pin that fails when its phrase is removed (18 of 18 new phrases
checked). The new validator line does not contradict APPROVAL BIAS or "NOT YOUR
JOB": it is an explicit, scoped exception, placed directly under the
"impossible" line it qualifies.

One residual gap remains. It is half of the prior 4b Minor that was not
adopted. After approval, user re-approval is required only when a section is
*re-planned*. A first design-class deviation (no patch-on-patch signal) is
re-checked by `validator`/`critic`. It is then taken off the DELIVER list, and
the user may never see it. That contradicts the case study's own stated
rationale.

## Status of prior findings

| Prior finding | Severity | Status | Evidence at 9ecc9cf |
|---|---|---|---|
| New pins hard-code themed agent names | Major | **Fixed** [VERIFIED] | `tests/test_agent_definitions.py:3278`: ``critic = text.index(f"red-team it with `{_themed('critic')}`")``. Ran in a `git archive HEAD` scratch export after `apply_theme.py philosophers` ("14 file(s) had refs updated"): `Ran 126 tests ... OK`. The new phrases that keep a literal `` `validator` `` are theme-safe, because `validator` is not in `_crew_common.PAIRS` (`scripts/_crew_common.py:33-44`). |
| Validator's charter does not back the re-check | Minor | **Fixed** [VERIFIED] | `agents/validator.md:44`: `- An amendment that breaks one of the plan's own Success Criteria is a contradiction, even if the plan is still buildable.` It is pinned in `test_validator_charter_backs_the_contradiction_rule`, and the pin is scoped to the "3. Critical Blockers Only" slice. Case study row `:93` now describes the charter accurately. |
| 4b skips the approval gate and has no bound | Minor | **Fixed as described** [VERIFIED]. A residual is filed below as a new Minor. | `agents/orchestrator.md:579-582`: `run steps 1–5` … `If that sends a section back to re-plan, the re-planned section returns to the user for re-approval before the next wave, and the 2-round bound applies there too.` |
| Step 3 names agents that may never have run; cost note wrong | Minor | **Fixed** [VERIFIED] | `:307`: ``plan (`planner`, or you for a self-authored plan) to re-plan it as a whole, and``. `:316-317`: ``sensitivity flag), the `validator` re-check alone suffices, unless the`` / ``amendment itself carries a sensitivity flag: then fire `critic` on the delta.``. Case study §7 cost bullet rewritten to match ("The step fires on any amendment"). |
| "Rejected approach" has no home; planner has no re-plan mode | Minor | **Fixed** [VERIFIED] | `agents/planner.md:121`: `  **Rejected approach**: (design class only) the old approach and why it was dropped`. `:124-125`: ``When re-planning a section sent back by an amendment, keep the `## Amendments` `` / `log and fill that entry's **Rejected approach** field.` |
| Info: critic single pass / delta dispatch lacks context | Info | **Fixed** [VERIFIED] | `:314`: `the Discovery Brief digest, and an instruction not to repeat round-1`. SINGLE PASS is untouched. |
| Info: round-2 local amendments unchecked; "round" undefined | Info | **Open**. It is still acceptable as Info (see below). | `:323`: `5. **Bound it.** Run at most 2 re-evaluation rounds. If round 2 still produces` (unchanged) |
| Info: no Amendments slot in Present-the-plan | Info | **Fixed** [VERIFIED] | `:354-355`: `### Amendments` / `[Each amendment with its class (local / design), or "none".]` |
| Info: ordering rule unpinned; "one habit" not realised | Info | **Partly fixed**. "One habit" is now realised by a cross-reference (`:421`: `Re-evaluation step 4 (the intent check): one habit, not two.`). "Classify before re-checking" (`:327`) is still unpinned. | — |

## Findings

### [MINOR] A first design-class deviation after approval reaches execution without the user seeing it

**Category:** Bug (spec defect, implemented faithfully)
**File(s):** `agents/orchestrator.md:303-308`, `:578-583`, `:870`; case study `:144-147`
**Confidence:** [VERIFIED] for the text chain; [INFERRED] for the runtime consequence
**Status:** New. This is the unadopted half of prior Minor "4b skips the approval gate".

**Description:**
Rule 5 now requires user re-approval only when steps 1–5 *send a section back
to re-plan*. Step 2 re-plans only on the patch-on-patch signal: a second
amendment to the same area, or one that fixes an earlier amendment. So when a
builder makes the **first** deviation that changes a design or an interface
guarantee, the chain is:
1. Classify it as design.
2. There is no patch-on-patch signal, so nothing is re-planned.
3. `validator`, and `critic` on the delta, re-check it.
4. If neither objects and the goal has not widened, the next wave runs on a
   design the user never approved.

The deviation is also explicitly *not* carried to DELIVER ("not a finding to
carry"). DELIVER surfaces only the `<out-of-scope>` list. The only record is the
plan's `## Amendments` log, and nothing tells the orchestrator to show that log
to the user after approval. The case study's own rationale for 4b says "a design
change must not reach execution unseen". The rule as written does not guarantee
that.

**Evidence (at 9ecc9cf):**
- `agents/orchestrator.md:304-305`: `   was wrong, not merely incomplete. The patch-on-patch signal is a second` / `   amendment to the same area, or one that exists to fix an earlier amendment.`
- `agents/orchestrator.md:578-582`: `   do not drop them either. **A deviation that changes a task's design or an` / `   interface guarantee is an amendment, not a finding to carry:** run steps 1–5` / `   of Amendment Re-evaluation (PHASE 3) on it before the next wave. If that sends` / `   a section back to re-plan, the re-planned section returns to the user for` / `   re-approval before the next wave, and the 2-round bound applies there too.`
- `agents/orchestrator.md:870`: ``Present the `<out-of-scope>` list you collected during EXECUTE. Each line is a``
- case study `:146`: `bound applies there too: a design change must not reach execution unseen, and a`

**Impact (inferred):** Consider a builder that weakens a guarantee without
breaking any stated Success Criterion, for example a plan with no
delivery-guarantee line. That change ships under a design the user approved
differently, and the user is told nowhere. The headline incident (a resend that
breaks "exactly one row") is still caught: `validator` REJECTs it, the fix for
that is a second amendment to the same area, so it is re-planned and goes back
to the user. That is why this is Minor and not Major.

**Reproduction Steps:**
1. Take an approved plan that has no delivery-guarantee line.
2. In wave 1, a builder reports a `<deviations>` entry that changes an interface
   from at-most-once to at-least-once.
3. Follow the charter. The deviation is logged as design. It is not
   patch-on-patch, so nothing is re-planned. `validator` finds no broken
   criterion, and `critic` on the delta holds. Wave 2 is dispatched.
4. Expected per case study §4b: the user sees the design change before
   execution continues. Actual: the user is not told, and the change does not
   appear in DELIVER's findings list either.

**Recommended Fix:** In rule 5, widen the re-approval trigger from "if that
sends a section back to re-plan" to "for any design-class amendment". The
lighter alternative is to name post-approval design amendments in the next
wave's restatement, or in DELIVER's surfaced list. Pin the chosen wording.

---

### [INFO] Validator's framing lines and the new rule do not contradict each other (hazard check cleared)

**Category:** Maintainability
**File(s):** `agents/validator.md:25`, `:27`, `:30`, `:43-44`, `:53`, `:64`
**Confidence:** [VERIFIED]
**Status:** New

You asked for this check specifically. `:30` `**APPROVAL BIAS**: When in doubt,
APPROVE.` applies to doubt. A criterion broken by an amendment is not a judgement
call, so the bias does not reach it. `:64`
`"The approach might be suboptimal" → NOT YOUR JOB` concerns approach quality,
and breaking a criterion the plan states itself is a self-contradiction. That
matches the REJECT ground `:53` `Plan contradicts itself.`. The new line `:44`
sits directly under `:43` `Contradictions making the plan impossible.` and its
"even if the plan is still buildable" overrides that narrowing explicitly.

One soft tension remains. `:25` (`You exist to answer ONE question: … execute
this plan without getting stuck?`) and `:27` (`NOT here to: … question approach
choices`) frame the role as executability only, and the new ground goes beyond
executability. A one-clause pointer in `:25` would remove that tension. It is
optional.

Two scope notes:
- The rule covers *amendments* only. An original task that breaks a criterion
  is still not a stated ground. That fits the incident, but it is narrower than
  the prior recommendation.
- The 3-issue cap (`:54`) still means that more than 3 broken criteria take
  more than one round to surface.

---

### [INFO] Sensitivity-flag handling for local amendments is asymmetric

**Category:** Maintainability (spec ambiguity)
**File(s):** `agents/orchestrator.md:312-317`
**Confidence:** [VERIFIED]
**Status:** New

`:312`: ``For design amendments, also`` gates `critic` on class. Then `:316-317`:
``the `validator` re-check alone suffices, unless the`` / ``amendment itself
carries a sensitivity flag: then fire `critic` on the delta.``. Read literally:
- On a plan `critic` never saw, a *local* amendment that carries a sensitivity
  flag fires `critic`.
- On a plan `critic` did review, the same local, sensitive amendment does not.

The first case is defensible, because the amendment newly puts the plan over
`critic`'s firing threshold. The second case is not addressed. Suggested
wording: "an amendment that carries a sensitivity flag fires `critic` on the
delta whatever its class".

---

### [INFO] A self-authored plan has no `## Amendments` section for step 1 to append to

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:246`, `:300`
**Confidence:** [VERIFIED]
**Status:** New

`:246`: ``**For simpler plans**, create one yourself and save to `.sisyphus/plans/[name].md`.``
This gives the orchestrator no template, while `:300`
``1. **Log it.** Append it to the plan's `## Amendments` section with its source,``
assumes the section exists. The fix commit now names self-authored plans in
step 2, so the gap is more visible than before. Suggested fix: "use `planner`'s
plan template" at `:246`, or "create the section if absent" at `:300`.

---

### [INFO] "Round" is still undefined, and now also spans waves

**Category:** Bug (edge case)
**File(s):** `agents/orchestrator.md:323`, `:582`
**Confidence:** [INFERRED]
**Status:** Open (carried over from the prior Info)

The prior Info still applies: a local fix from round 2 is never re-checked. The
fix commit adds one more ambiguity. `:582` "the 2-round bound applies there too"
does not say whether the count is per deviation or across the whole of
EXECUTE. Read per deviation, the bound does not stop the wave-after-wave loop
the case study (`:146-147`) says it prevents. This is still acceptable as Info,
because the patch-on-patch signal plus user re-approval puts a human in that
loop. Suggested wording: "count rounds per plan area across waves".

---

### [INFO] The module-gate acknowledgement is in the commit message only

**Category:** Maintainability (process)
**File(s):** commit 9ecc9cf message; `scripts/module_gate.py:100`
**Confidence:** [VERIFIED]
**Status:** New

`python scripts/module_gate.py --base origin/main` prints
`module-gate: PASS … acknowledged: tests/test_agent_definitions.py [grew] 3257 -> 3418 lines (+161 net …)`,
because the gate reads `git log base..head` messages. The brain note
`module-gate-ack-belongs-in-the-pr-body-upfront.md` advises putting the line in
the PR body as well when the PR is opened. Put it there too.

The split-declined verdict itself is reasonable. The file is a set of
independent phrase pins that share read-only helpers, and the repo's
`Test tripwire` doctrine treats test length as weak evidence of incohesion.

---

## Plan Conformance

The spec is case study §4 at 9ecc9cf. The case study was edited in the same
commit, so for each change the charter text was compared with the spec text.

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| 4a step 2 | Re-plan goes to whoever authored the plan; Rejected approach field | Met | `orchestrator.md:306-309` matches case study `:116-118` ("you" in the charter, "the orchestrator" in the spec) |
| 4a step 3 | Delta critic carries the Brief digest and the no-repeat rule; no-critic plans | Met | `orchestrator.md:313-317` matches case study `:120-127` |
| 4b | Steps 1–5; re-planned section returns to the user; bound applies | Met (as written) | `orchestrator.md:579-582`. The spec's rationale ("must not reach execution unseen") goes further than its rule (Minor above). |
| 4b | Present-the-plan `### Amendments` slot | Met | `orchestrator.md:354-355` |
| 4b | Scope-Drift Reflex points at step 4 | Met | `orchestrator.md:420-421` |
| 4c | Rejected approach field; keep the log on re-plan | Met | `planner.md:121`, `:124-125` |
| §3 row / §7 | Validator REJECT ground made explicit; cost note corrected | Met | `validator.md:44`; case study `:93`, §7 cost bullet |
| 4e | A pin per change, proven to bite, theme-safe | Met | 13 tests in the class. 18 of 18 new phrases turn the class red when removed (scratch export). 126 of 126 pass under the philosopher theme. |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Theme portability of `tests/` | Pass | Philosopher-themed scratch export: `test_agent_definitions` 126 OK |
| Pins bite | Pass | Mutation script: 18 of 18 new phrases RED; the unmutated export is OK afterwards |
| Full suite | Pass | `PYTHONPATH=scripts python -m unittest discover -s tests`: `Ran 3214 tests … OK (skipped=1)` |
| Codex mirror | Pass | `gen_codex_agents.py --check` rc=0. `validator` has no Codex mirror (`harnesses/codex/agents/` has no `validator.toml`), and no other copy of the charter exists (only `agents/validator.md` holds "APPROVAL BIAS") |
| docs_site generators / harness tests | Pass | `test_gen_*.py` OK; `harnesses` OK |
| Lint | Pass | `ruff@0.16.10 check tests/test_agent_definitions.py`: All checks passed |
| Validator APPROVAL BIAS / NOT YOUR JOB | Pass | No contradiction (Info above) |
| Critic SINGLE PASS | Pass | Unchanged; the delta dispatch is a separate invocation |
| PHASE 3 approval gate after mid-execution changes | Warning | Re-plans are gated; a single design amendment is not (Minor) |
| Module gate | Pass | `module_gate.py --base origin/main`: PASS, acknowledged via the commit message |
| Secrets / private names / bare `#N` | Pass | `scrub_check.py`: clean. No `#<digit>` in the commit message or in added lines. |
| Brain memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | No recorded failure mode reintroduced; the module-gate note is applied above. Merge note: squash, per `merge-commit-duplicates-changelog.md`. |

## Recommendations

1. (Minor) Widen rule 5's re-approval trigger to any design-class amendment
   after approval, or at least surface such amendments to the user before the
   next wave. Align case study §4b's rule with its rationale, and pin the
   wording.
2. (Info, optional) Make sensitivity-flag amendments fire `critic` whatever
   their class. Give self-authored plans the `## Amendments` section. Define a
   round per plan area across waves. Pin "Classify before re-checking". Add a
   one-clause pointer to the new ground in validator's Purpose line.
3. When opening the PR, copy the `Module-check:` line into the PR body, and
   squash-merge.

None of these blocks the branch.

## Files Reviewed

- `agents/orchestrator.md` (PHASE 3: critic dispatch, Amendment Re-evaluation, Present the plan; PHASE 4: Scope-Drift Reflex, After Each Task rule 5; PHASE 6: Surface the Carried-Forward Findings)
- `agents/validator.md` (full purpose, checks, decision framework, anti-patterns)
- `agents/planner.md` (plan template, Amendments section)
- `tests/test_agent_definitions.py` (`TestAmendmentReEvaluation` in full; `_themed`, `_flat`, `_heading_section`)
- `docs/case-studies/agent-evaluation/04-amendments-nobody-re-evaluates.md` (§3 table, §4a–4c, §7; full diff of the fix commit)
- `scripts/_crew_common.py` (`PAIRS`), `scripts/module_gate.py` (header, ack regex), `.github/workflows/tests.yml` (CI commands)
- `~/.claude/memory/repo/nescio-ai/` (MEMORY.md index, `module-gate-ack-belongs-in-the-pr-body-upfront.md`)
- Prior report `docs/reports/2026-12-31-1511-amendment-re-evaluation.md`
