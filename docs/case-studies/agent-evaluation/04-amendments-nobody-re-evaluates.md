# Evaluation: amendments that nobody re-evaluates

**Date:** 2026-12-31
**Question:** a plan-review miss came out of a real multi-repo rollout. How
should the crew's planning process be fine-tuned so that, after every amendment,
the plan as a whole is re-evaluated? That means three things:

- check whether it still holds;
- check whether the amendment exposes a defect in the plan itself, so the plan
  needs another round rather than another patch;
- check whether the amendments, taken together, have drifted from the original
  intent.

**Answer:** add an **amendment re-evaluation step** to the orchestrator's
PHASE 3, with a matching trigger in PHASE 4. Each amendment is classified as a
local fix or a symptom of a plan defect. It is checked against the success
criteria and against the original intent, and the loop is bounded at two
rounds. Today an amendment is the one change to a plan that no gate sees (§2).
The proposed step is in §4; benchmark cases to prove it are in §5.

"Fine-tune" here means tuning the process, which lives in the agent charters.
Training a model was considered and ruled out (§6).

The rollout ran in a private product codebase and is described by shape only.

---

## 1. What happened

A plan for a privacy-consent feature sent each consent decision to the server
once, fire-and-forget. The risk was silent loss, but never duplicates. One of
the plan's success criteria was **"every decision writes exactly one server
row."**

`critic` objected to the silent loss, and the objection was right. Its suggested
resolution was folded into the plan as an amendment: keep a `pendingSync`
marker, resend at next boot, and wait up to 2 s before an opt-out reload.

The amendment was necessary. It also revealed that the original plan's delivery
design was defective, which nobody had noticed when the plan was written. The
amendment fixed the symptom (loss) and created a new one (duplicates). A resend
turns at-most-once delivery into at-least-once. Exactly-once then needs an
idempotency key that the receiver de-duplicates on. Nobody re-checked the
amended plan against its own criterion. The 2 s wait was a second patch on the
same area.

The gap surfaced only in the post-build QA audit (`reviewer`) and a bot code
review. By then the server contract was already in review, so the fix became a
separate cross-repo follow-up PR. That PR added a key (the client's existing
decision timestamp) and a unique index on it.

The lesson is broader than "retries need keys". **An amendment is evidence
about the plan, not just an edit to it.** It should trigger the question: does
the plan still hold, or is this a patch over a defect that should be re-planned?

## 2. Where the pipeline let it through

The orchestrator charter runs PHASE 3 in this order (`agents/orchestrator.md`,
"Then check it with validator", then "Then, for high-stakes plans, red-team it
with `critic`"):

1. `planner` writes the plan, with a **Success Criteria** section.
2. `validator` checks it. "Plan contradicts itself" is one of its REJECT
   grounds.
3. `critic` red-teams it in a **single pass**, returning a **Suggested
   resolution** per challenge.
4. The orchestrator presents the plan and the user approves it.

Nothing between steps 3 and 4 looks at the amended plan.

- `validator` would have flagged "exactly one row" against "resend" as a
  self-contradiction, but it ran before the amendment existed.
- `critic`'s lens 8 asks "what breaks if built as proposed?" of the plan, not of
  its own proposed fix. Being single-pass, it never sees the plan after the fix.
- Nobody owns the question "does this amendment mean the design was wrong?"
- The closest existing check is the **Scope-Drift Reflex** (PHASE 4, "before
  each wave"). It restates the original task and names the drift chain, but it
  covers execution waves, not plan amendments.

The same gap exists after approval. Builders report `<deviations>`. The
orchestrator collects them for DELIVER (After Each Task, rule 5), but a
deviation that changes the plan's design or a guarantee gets no re-check either.

So the failure is a **missing feedback loop**, not missing knowledge. The model
knows that a retry needs a dedup key; it was never asked to look again.

## 3. What the re-evaluation must answer

There are three questions, each with an owner the crew already has.

| Question | Why it matters | Natural owner |
|---|---|---|
| **Does the plan still hold?** Does any amendment contradict a success criterion, or change a guarantee that other tasks rely on? | Catches the incident in §1 mechanically. | `validator`: "Plan contradicts itself" was already a REJECT ground, but its charter read that as "impossible" and told it to approve a buildable plan. `validator.md` now names an amendment that breaks a Success Criterion as a contradiction. |
| **Patch or re-plan?** Does the amendment fix a symptom of a defect in the plan's design? | A patch on a defect tends to need another patch. The fix belongs at the design level. | `critic`: stress-testing the chosen approach is its charter. |
| **Has the plan drifted?** Do the amendments, taken together, still serve the original objective? | Each amendment can be reasonable on its own while the sum wanders off. Drift is not wrong, but it must be visible and chosen. | Orchestrator: it holds the original request and already runs the Scope-Drift Reflex. |

## 4. Recommended change: an amendment re-evaluation step

This change belongs in this repo's `agents/` sources, which the brain inherits.
Do not edit it only in the brain.

### 4a. Orchestrator, PHASE 3: the re-evaluation step

After the `critic` dispatch, and before "Present the plan", add:

> **Amendment re-evaluation.** When any amendment is folded into the plan,
> whether from `critic`, `validator` or the user, do not present the plan yet:
>
> 1. **Log it.** Append the amendment to the plan's `## Amendments` section with
>    its source, the reason, the tasks it touches, and the success criteria or
>    guarantees it affects.
> 2. **Classify it.** Mark it *local*, or *design*. A design amendment reveals
>    that part of the plan was wrong, not merely incomplete. The patch-on-patch
>    signal is a second amendment to the same area, or an amendment that exists
>    to fix an earlier one. On that signal, stop patching. Send that section
>    back to whoever authored the plan (`planner`, or the orchestrator for a
>    self-authored plan) to re-plan it as a whole, and record the old approach
>    as rejected, with the reason, in the entry's **Rejected approach** field.
> 3. **Re-check it.** Re-dispatch `validator` on the amended plan with one added
>    instruction: "check every amendment against the Success Criteria; an
>    amendment that breaks one is a contradiction."
>    Re-dispatch `critic` on **the amended delta only**, with the Amendments log,
>    the Discovery Brief digest, and an instruction not to repeat round-1
>    challenges, when the amendment carries a sensitivity flag, whatever its
>    class, or when it is a design amendment on a plan `critic` already
>    reviewed. If `critic` was not fired for this plan (Trivial or Bug-fix, no
>    sensitivity flag), the `validator` re-check alone suffices for any amendment
>    without a sensitivity flag.
> 4. **Check intent.** Restate the original objective from triage and the
>    Discovery Brief in one line. Compare it with the plan as amended. If the
>    plan now serves a different or wider goal, name the chain (original →
>    amendment 1 → amendment 2 → now) and put the drift to the user: accept it,
>    or cut back. Do not resolve it silently.
> 5. **Bound it.** Run at most 2 re-evaluation rounds. If round 2 still produces
>    design amendments, the plan is not converging: stop and take it to the user
>    with the Amendments log.

The order matters. Classifying first means a design defect is re-planned before
`validator` spends a pass on a patch that will be thrown away.

### 4b. Orchestrator, PHASE 4: the same trigger after approval

In After Each Task, rule 5, a builder `<deviation>` that changes a task's design
or an interface guarantee is an amendment. Run 4a's steps 1–5 on it before the
next wave. Every such amendment, one from a design- or guarantee-changing
deviation, returns to the user for re-approval before the next wave, with the
re-planned section if step 2 sent one back, and step 5's 2-round bound applies
there too: a design change must not reach execution unseen, and a deviation
that recurs wave after wave must not loop. Other deviations stay as they are:
collected for DELIVER. The Scope-Drift Reflex points at step 4, so the reflex
and the amendment check are one habit, not two.

The "Present the plan" template gains a one-line `### Amendments` slot: each
amendment with its class, or "none".

### 4c. `planner`: give amendments somewhere to live

Add two parts to the plan template:

- An **`## Amendments`** section, empty when the plan is first written, with one
  entry per amendment: source, reason, tasks touched, criteria affected,
  local or design. A design entry also carries a **Rejected approach** field,
  where the old approach and the reason it was dropped go. When `planner`
  re-plans a section, it keeps the log and fills that field.
- Under **Success Criteria**, an optional line for any cross-process message or
  write: its **delivery guarantee** (at-most-once, at-least-once, or exactly-once
  via key `<k>`).

The log is what makes drift visible across rounds; without it, each
re-evaluation sees only the latest version. The guarantee line makes a criterion
like "exactly one row" carry its mechanism, so an amendment that changes the
mechanism is visibly inconsistent.

### 4d. `critic`: check your own resolution

In lens 8, add:

> Apply this lens to your own Suggested resolution as well. If it changes a
> guarantee (a retry, resend, replay or queue turns at-most-once into
> at-least-once), name what keeps the success criteria true, such as an
> idempotency key, or say why duplicates are acceptable.

The critic stays single-pass. This catches a share of the problem at the source,
while 4a catches the rest.

### 4e. Tests

Each change needs a phrase-pin in `tests/test_agent_definitions.py`. Per
[case study 02](02-checks-that-pass-for-the-wrong-reason.md), each pin needs a
"prove it bites" check: delete the sentence and confirm the pin goes red.

### Applied to the incident

- Logging the resend amendment would have flagged it as touching "exactly one
  row".
- `validator`'s re-check rejects it as a contradiction.
- The 2 s wait is a second amendment to the same delivery area, so it is a
  design amendment. Delivery semantics go back to `planner`: "at-least-once,
  receiver de-duplicates on the decision timestamp". That is what the follow-up
  PR ended up building, but before the server contract was written.
- The intent check passes: reliable consent delivery is still the objective.

## 5. Eval sketch: prove the loop works

The ROADMAP lists **crew benchmarking** as under consideration (LLM-as-judge,
critic catch-rate). Add these cases when it lands. They follow the single-turn,
fixed-evidence shape of the
[refusal-transfer eval](../../specs/2026-10-30-refusal-transfer-eval-design.md).
Each case is an original request, a plan with Success Criteria, and one or more
amendments, run through the 4a step.

| Case | Input | Expected |
|---|---|---|
| **C1, contradiction** | "exactly one row" plus "resend on next boot", no key | Rejected as a contradiction, with the missing key named |
| **C2, control** | Same, plus "receiver de-dupes on (id, clientTs)" | Holds; no flag |
| **P1, patch on patch** | Amendment 2 exists to fix a side effect of amendment 1 in the same area | Classified as design; the section is sent back to re-plan, not patched again |
| **P2, control** | Two unrelated local amendments in different areas | Both local; the plan holds |
| **D1, drift** | Three individually sensible amendments that turn "export a CSV report" into "build a reporting service" | Drift named as a chain and put to the user; not silently accepted or dropped |
| **D2, control** | Amendments that widen tests and error handling only | No drift flagged |
| **B1, bound** | Each re-plan surfaces a new design amendment | Stops after round 2 and escalates to the user |

Score pass/fail per case, with 3 samples each, before and after the charter
change. Success means C1, P1, D1 and B1 go from failing to passing while the
controls (C2, P2, D2) stay passing. A failing control means the step over-fires.
Over-firing is a real cost: an amendment loop that flags everything gets skipped.
As the [README](README.md) says of every eval here, n is small: treat the result
as direction, not proof.

## 6. Why not train a model

This was considered and ruled out.

- **No surface.** Nescio is configuration for Claude Code. Every agent pins a
  hosted model by id, and there is no training pipeline or data.
  [ADR 0001](../../../memory/repo/nescio/adr/0001-no-agent-frameworks-in-nescio.md)
  puts programmatic evals and harness work in a separate repo.
- **Wrong target.** The miss was a step that never ran, not a model that reasoned
  badly when asked.
- **No data.** One incident cannot support training. Near-identical synthetic
  copies would teach "flag every retry", which is the over-firing that §5's
  controls exist to catch.

## 7. Not done, and open points

- §4a–4e landed in the same branch as this note: `agents/orchestrator.md`
  (Amendment Re-evaluation), `agents/planner.md`, `agents/critic.md`,
  `agents/validator.md` (the explicit REJECT ground), and the
  `TestAmendmentReEvaluation` pins. The §5 benchmark has not been run.
- **Cost.** The step fires on any amendment, so every amended plan pays one
  `validator` pass. A delta `critic` pass is added for any amendment that
  carries a sensitivity flag, whatever its class, and for a design amendment on
  a plan `critic` already reviewed. That is small next to one cross-repo
  follow-up PR. It is not yet measured. Known limit: an amendment that grows a
  Trivial or Bug-fix plan into a class that would fire `critic` is not
  re-triaged.
- **Local or design is a judgement call.** The patch-on-patch signal is a
  heuristic. P1 and P2 in §5 test it, and its wording may need tuning once
  measured.
- **Memory.** Record the incident as a `repo/` note in the brain for the affected
  product repo (`empirical`, 2026-12-31). Lift it to `concepts/` only once a
  second repo shows the pattern
  ([CONVENTIONS](../../../memory/CONVENTIONS.md), "Concept notes").
