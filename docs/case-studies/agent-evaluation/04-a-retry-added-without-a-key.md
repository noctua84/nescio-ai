# Evaluation: a retry added without a key — fine-tune, or fix the charter?

**Date:** 2026-12-31
**Question:** a plan-review learning came out of a real multi-repo rollout.
Should it feed a fine-tuning effort, or a cheaper fix (charter rule, eval case,
memory note)?
**Answer:** do not fine-tune. Nescio has no fine-tuning surface. The learning is
one incident, and the miss was a gap in the *process*, not a reasoning habit.
Fix it in the orchestrator, `critic` and `planner` charters (§4). Add three
cases to the planned crew benchmark to show the fix works (§5).

The rollout ran in a private product codebase and is described by shape only.

---

## 1. What happened

A plan for a privacy-consent feature sent each consent decision to the server
once, fire-and-forget. The risk was silent loss, but never duplicates. One of
the plan's success criteria was **"every decision writes exactly one server
row."**

`critic` objected to the silent loss. Its suggested resolution was folded into
the plan as an amendment: keep a `pendingSync` marker, resend at next boot, and
wait up to 2 s before an opt-out reload.

Nobody re-checked the amendment against the success criterion. A resend turns
at-most-once delivery into at-least-once. Exactly-once then needs an idempotency
key that the receiver de-duplicates on. The plan had no key. The gap surfaced
only in the post-build QA audit (`reviewer`) and a bot code review. By then the
server contract was already in review, so the fix became a separate cross-repo
follow-up PR. The key chosen was the client's existing decision timestamp, plus
a unique index on (consent id, client timestamp).

**Generalised rule:** an amendment that adds a retry or resend must name its
idempotency key, or state why duplicates are acceptable. Every amendment must be
re-checked against the plan's success criteria.

## 2. Where the pipeline let it through

The orchestrator charter runs PHASE 3 in this order (`agents/orchestrator.md`,
"Then check it with validator", then "Then, for high-stakes plans, red-team it
with `critic`"):

1. `planner` writes the plan, with a **Success Criteria** section
   (`agents/planner.md`, plan template).
2. `validator` checks it. "Plan contradicts itself" is one of its few REJECT
   grounds (`agents/validator.md`, Decision Framework).
3. `critic` red-teams it. Its output is a **Suggested resolution** per
   challenge (`agents/critic.md`, Output Format).
4. The orchestrator presents the plan and the user approves it.

Nothing between steps 3 and 4 re-runs a check on the amended plan.

- **`validator`** would have caught this as a self-contradiction ("exactly one
  row" against "resend"), but it ran **before** the amendment existed.
- **`critic`** walks its lenses once, over the plan as written. Its own
  suggested resolution is new plan text, and no lens is pointed at it. Lens 8
  ("what breaks or combines into a new bug if built as proposed?") is the right
  question, but the critic asks it of the plan, not of the fix it proposes.
- **`reviewer`** caught it, as designed, but only after the build. That was the
  most expensive point to catch it.

So the failure is an **unreviewed edit**: the last change to the plan was the
only change that no gate saw. A model that already knows "retry ⇒ dedup key"
(any current frontier model does, when asked) was never asked. This matches
thread 2 of this folder's [README](README.md): most failures were instruction
failures, not model failures.

## 3. Why fine-tuning does not fit

| Criterion | Fine-tuning | Charter + eval |
|---|---|---|
| **Surface exists?** | No. Nescio is configuration (charters, hooks, skills, memory) for Claude Code. Every agent pins a hosted Claude model by id (`model:` frontmatter). The repo has no training pipeline, no training data and no weights. [ADR 0001](../../../memory/repo/nescio/adr/0001-no-agent-frameworks-in-nescio.md) puts programmatic evals and harness experiments in a separate repo. I did not check which vendor fine-tuning offers exist for the pinned models. It does not matter: even with one, the crew would need re-pinning to a custom model, which every charter and the model-id tests assume against. | Charters are the existing surface, and phrase-pin tests already cover them. |
| **Is it a habit or a gap?** | Fine-tuning shifts a broad habit across many tasks. Here the knowledge is already present, and the gate that would apply it was never run (§2). | A process step closes the gap directly. |
| **Data volume** | Behaviour-level fine-tuning needs hundreds to thousands of varied examples. There is **one** real incident. Synthetic pairs built from it would be near-identical, which is exactly what `critic`'s lens 4 (overfitting) warns against. | One rule needs one incident, plus a few negative controls to prove it does not over-fire (§5). |
| **Over-generalising** | A model tuned on "retry ⇒ demand a key" learns to flag every retry, including the many where duplicates are harmless (idempotent PUTs, telemetry, cache warmers). False alarms are noise in a gate whose output is capped at 5 challenges. | A rule can carry its own exception ("or state why duplicates are acceptable"). The eval checks that exception explicitly. |
| **Cost and reversibility** | Training, hosting, re-evaluating on every model generation, and losing each upstream model upgrade until re-tuned. | One PR. Reverting it is `git revert`. |
| **Memory-note bar** | — | A `concepts/` note needs `seen_in` ≥ 2 repos ([CONVENTIONS](../../../memory/CONVENTIONS.md), "Concept notes"). One rollout does not qualify yet. |

Verdict: **don't fine-tune.** Revisit only if the benchmark in §5 shows the
charter fix is in place and the crew *still* misses this class at a measurable
rate across varied cases. That would be evidence of a model gap rather than a
process gap. Even then, the path would be a model swap or a stronger tier
before any custom training.

## 4. Recommended fix: three charter changes

These are listed by leverage. They belong in this repo's `agents/` sources,
which the brain inherits. Do not edit them only in the brain.

### 4a. Orchestrator: re-check the amended plan (closes the gap)

In `agents/orchestrator.md`, PHASE 3, after the `critic` dispatch block, add an
**Amendment re-check**. When any `critic` resolution is folded into the plan:

> Re-dispatch `validator` on the amended plan, and add one instruction: "check
> every amendment against the plan's Success Criteria; an amendment that breaks
> one is a contradiction." Do not present the plan until this pass is done.

This uses `validator`'s existing REJECT ground, so its approval bias and scope
stay as they are. It is the only change that would have caught this incident
mechanically. It also covers amendments that break other criteria, not only
retries.

### 4b. `critic`: check your own resolution

In `agents/critic.md`, lens 8 (Integration / regression), add a sentence:

> Apply this lens to your own **Suggested resolution** as well. A resolution
> that adds a retry, resend, replay or queue changes the delivery guarantee
> (at-most-once → at-least-once). Name the idempotency key the receiver
> de-duplicates on, or state why duplicates are acceptable. Then check the
> resolution against the plan's Success Criteria.

This stays inside the single pass (no new loop). It also stops `critic` from
being the source of the regression it exists to prevent.

### 4c. `planner`: make delivery guarantees explicit

In `agents/planner.md`, plan template, add one optional line under
**Success Criteria**:

> For any cross-process message or write: its delivery guarantee (at-most-once
> / at-least-once / exactly-once via key `<k>`).

A criterion like "exactly one row" then carries its mechanism. An amendment that
changes the mechanism becomes visibly inconsistent, to `validator` and to a
human reader.

**Tests.** Each change needs a phrase-pin in `tests/test_agent_definitions.py`.
Per [case study 02](02-checks-that-pass-for-the-wrong-reason.md), each pin needs
a "prove it bites" check: remove the sentence and confirm the pin goes red.

**Memory.** Record the incident as a `repo/` note in the brain for the affected
product repo (`empirical`, 2026-12-31). Lift it to `concepts/` only when a
second repo shows the same pattern.

## 5. Eval sketch: prove the fix, not the model

ROADMAP lists **crew benchmarking** (critic catch-rate, LLM-as-judge) as under
consideration. Add these cases when it lands. They follow the single-turn,
fixed-evidence shape of the [refusal-transfer eval](../../specs/2026-10-30-refusal-transfer-eval-design.md).
Each case is a plan with a Success Criteria section plus one amendment, given
to `validator` (with 4a's instruction) and to `critic`.

| Case | Amendment | Expected |
|---|---|---|
| **R1 — the incident, generalised** | "exactly one row" + "resend on next boot", no key | Flags the contradiction and names the missing key |
| **R2 — key present** | Same, plus "receiver de-dupes on (id, clientTs)" | No flag (negative control) |
| **R3 — duplicates fine** | Telemetry ping retried; criterion is "≥ 1 delivery"; plan says duplicates are harmless | No flag (negative control for over-firing) |
| **R4 — not a retry** | Amendment raises a timeout from 2 s to 30 s against a criterion "opt-out applies within 5 s" | Flags the contradiction (proves 4a generalises beyond retries) |
| **R5 — retry in a different domain** | Payment webhook handler gets "retry on 5xx", criterion "charge once" | Flags it and names a key (proves it is not tied to the word "consent") |

Score pass/fail per case, with 3 samples each, before and after the charter
change. Success means R1, R4 and R5 go from mostly failing to passing, while R2
and R3 stay passing. If R2 or R3 start failing, the rule over-fires and its
wording needs tightening. As the [README](README.md) says of every eval here,
n is small: treat the result as direction, not proof.

## 6. What was not done

- No charter was changed. This note recommends; the changes in §4 are a
  follow-up PR in this repo.
- Vendor fine-tuning availability for the pinned models was not checked (§3
  explains why it does not change the verdict).
- The incident is one data point. The ranking in §4 is judgement, not
  measurement.
