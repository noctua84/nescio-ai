# Roadmap

Where Nescio is going. This is **directional, not dated** — priorities shift, and
"I don't know when" is a valid answer here too. Each item links a tracking issue;
the [open issues](https://github.com/noctua84/nescio-ai/issues) are always the
source of truth.

Tags map an item to a [milestone](https://github.com/noctua84/nescio-ai/milestones):
`loop`, `readiness`, `cross-repo`. `parked` means the *Parked* milestone —
deliberately held, for one of three distinct reasons (blocked on evidence, blocked
on tooling that isn't built yet, or a taste call to revisit later), so check the
issue before assuming which. Held is **not** neglected. Untagged items aren't
milestoned yet.

This file lists **planned features**, not the backlog. An item appears here
because a maintainer applied the `roadmap` label to its issue — bugs, CI and
release plumbing, docs debt, and housekeeping are tracked as issues and shipped
normally, without a line. The full criteria are in
[CONTRIBUTING.md](CONTRIBUTING.md#what-goes-on-the-roadmap).

This file is machine-checked against GitHub by
`scripts/check_roadmap_drift.py`, which reports labelled work that is missing
here and entries whose issue is closed. It only ever reports — the prose below
is hand-written and nothing rewrites it.

## Shipped

Capabilities, not releases — this section is deliberately coarse so it doesn't
need rewriting every time a version goes out.

- The crew + lifecycle (triage → discover → analyze → plan → execute → verify → deliver).
- Principled refusal and the pre-build `critic` red-team pass.
- A dedicated implementer (`builder`) and the Delivery Boundary Check that routes
  work to it, so deciding *what* to build stays separate from building it.
- The learning loop's core: session-trail capture (Stop hook), `/harvest-memory`
  distillation, human-gated promotion into version-controlled `memory/`, and
  harvest-aware pruning so un-harvested learnings can't age out.
- A learning log that keeps its whole history — the 150-line compaction is retired,
  so the promotion record stays a usable dataset for the generalization tier rather
  than a rolling window that discards its own evidence.
- A write path through that loop you can actually trust: a harvest watermark, a
  promotion receipt, and stamp rollback when a promotion doesn't land
  ([ADR 0003](memory/repo/nescio/adr/0003-learning-loop-write-path-verified.md)).
- Repo-readiness assessment (`assess_repo_readiness`) and the SessionStart harvest nudge.
- Readiness computed deterministically from the learning trail
  (`scripts/compute_readiness.py`) — a measured signal, not a self-report.
- Theme-aware overlay-sync for downstream instances (`sync_from_upstream`, with a `--diff` preview).
- A dependency-free, cross-platform installer that deep-merges into your existing
  Claude config, adopts **just the parts you want** (`--settings agent,plugins`),
  and never destroys a working setup.
- A documentation site (`docs_site/`, with the agent catalogue generated from
  frontmatter) and a brand package (`brand/`).
- A roadmap that checks itself — `scripts/check_roadmap_drift.py` runs in CI and
  reports drift against open issues and milestones without ever rewriting the prose.

Per-release detail lives in [CHANGELOG.md](CHANGELOG.md).

## Learning loop & memory — [Epic #43](https://github.com/noctua84/nescio-ai/issues/43)

The memory subsystem, end to end: capture → harvest → promote → generalize → measure.

**Pending architecture change — read this before picking anything below up.**
`memory/` stops being the system of record. Semantic retrieval moves to a separate
HTTP service (`nescio-memory`: PostgreSQL + pgvector, `qwen3-embedding:0.6b` at 384
dimensions), recorded in
[ADR 0005](memory/repo/nescio/adr/0005-memory-moves-to-a-retrieval-service.md),
which supersedes ADR 0002. The service boundary is deliberate: it keeps the
framework's install path dependency-free, per ADR 0001.

The entries below are **re-scoped, not rewritten.** #11 and #41 are largely answered
or made moot — ingest and query are what the service provides, and an Obsidian view
over `memory/` assumes the files stay the record. #10 and #34 keep their intent but
change shape against a service. #35, #36, #38, #40 and #70 are unaffected, because
they sit on the capture and readiness side rather than on storage. The
unmilestoned wiki-engine work hardens the `MEMORY.md` generator that a database
replaces — worth holding rather than extending.

What the move costs is the part worth reading. Four properties are free while memory
is files in git — the review gate (which *is* a diff review), symlink distribution,
history and correction, and any way to read the corpus back out — and none of them
transfer. See #160.

- [#160](https://github.com/noctua84/nescio-ai/issues/160) — memory moves to a retrieval service: egress, retraction, provenance + curation metadata, a replacement review gate, distribution, migration
- `cross-repo` [#10](https://github.com/noctua84/nescio-ai/issues/10) — cross-repo generalization tier (learning-path step 2)
- `cross-repo` [#11](https://github.com/noctua84/nescio-ai/issues/11) — knowledge ingest + query + capture bridge (step 3)
- `cross-repo` [#34](https://github.com/noctua84/nescio-ai/issues/34) — learning-store bridge: CI review-learnings ↔ brain (phase 2.2)
- `readiness` [#35](https://github.com/noctua84/nescio-ai/issues/35) — confidence-decay & re-validation for stale promoted memory
- `parked` [#36](https://github.com/noctua84/nescio-ai/issues/36) — diversity-weighted promotion + same-condition inversion
- `parked` [#38](https://github.com/noctua84/nescio-ai/issues/38) — consolidation cadence: scheduled "sleep" reflection over memory
- `readiness` [#40](https://github.com/noctua84/nescio-ai/issues/40) — orchestrator PR-observation retro + automatic harvest
- `readiness` [#70](https://github.com/noctua84/nescio-ai/issues/70) — derive a clean-vs-flagged session verdict from the transcript, replacing `readiness.md`'s insufficient-data state

## Earned autonomy — [Epic #33](https://github.com/noctua84/nescio-ai/issues/33)

Unattended action is deliberately **not** on by default. It's gated behind a
readiness signal the learning loop produces, and rolled out per-repo.

- `parked` [#32](https://github.com/noctua84/nescio-ai/issues/32) — earned per-repo autonomy dial + charter evolution (phase 3)
- [#39](https://github.com/noctua84/nescio-ai/issues/39) — mid-task checkpoint / resume (+ fork) for the orchestrator lifecycle
- `parked` [#37](https://github.com/noctua84/nescio-ai/issues/37) — a gradual "Confidence & gaps" signal on specialist agents

## Interoperability

- [#29](https://github.com/noctua84/nescio-ai/issues/29) — adapter layer so the crew can also drive OpenAI Codex CLI (hooks / agents / skills / MCP)

## Installer & onboarding

- **A2 — section-level `CLAUDE.md` import** (`CLAUDE.d/`) — adopt individual instruction sections, not the whole brief. *(Planned; spec drafted.)*
- **Layer B — LLM-assisted config reconciliation** — a post-install skill that reads your existing `settings.json`/`CLAUDE.md` and the framework's and proposes a *conscious merge*, flagging conflicts instead of clobbering. The differentiator. *(Planned; explored.)*

## Ergonomics & workflow

- `loop` [#59](https://github.com/noctua84/nescio-ai/issues/59) — dispatch template: branch from the fetched remote ref (the detached-HEAD guard itself has shipped; this is the remaining follow-up)
- `loop` [#52](https://github.com/noctua84/nescio-ai/issues/52) — review pipeline: parity check vs downstream + close the `claude-code-action` freshness gap
- [#58](https://github.com/noctua84/nescio-ai/issues/58) — a `postmortem` skill for multi-repo incident write-ups
- [#20](https://github.com/noctua84/nescio-ai/issues/20) — heavyweight `/pr-review` multi-agent fan-out (opt-in)
- [#21](https://github.com/noctua84/nescio-ai/issues/21) — optional machine-local statusline (model / context / repo / PR / work-item)
- [#22](https://github.com/noctua84/nescio-ai/issues/22) — optional headless GitHub Action to auto-run `dependency-pr-ci-fix` on a red bump PR

## Static analysis

Thirty thousand lines of Python were gated by review alone. A ruff lint gate now
runs in CI, added one rule family per PR so the gate is green from the day it
lands rather than after a cleanup sprint; `pyproject.toml` holds the ruleset and
the job reads it, so a local run and CI cannot diverge. Phases 1 and 2 (`E9`, `F`)
have shipped.

- `static-analysis` [#139](https://github.com/noctua84/nescio-ai/issues/139) — no linter, formatter or type checker ran anywhere; the remaining question is which of the three the gate should eventually cover
- `static-analysis` [#140](https://github.com/noctua84/nescio-ai/issues/140) — 7 of 12 PR checks are defined outside the repo, so `.github/workflows/` no longer describes what gates a PR

The rollout's remaining phases are tracked under the milestone rather than here,
because they are execution rather than direction: UP017, and clearing `RUF100` by
hand per [ADR 0006](memory/repo/nescio/adr/0006-lint-suppressions-are-documentation.md),
which found that an "unused" `# noqa` is this repo's record of a deliberate
deviation and must not be deleted wholesale by `--fix`.

## Under consideration

- **Crew benchmarking** — turn the shipped evaluation skills (`agent-evaluation`,
  `prompt-evaluation-harness`) inward: a fixed scenario suite scored by an
  LLM-as-judge, measuring routing correctness, `critic` catch-rate, and
  refusal-when-appropriate. Not yet tracked as an issue.
- **Stack skills — pilot.** Framework knowledge delivered as skills that builders
  read on demand, rather than as framework-specific agents. The orchestrator
  detects the stack and names matching skills in its Discovery Brief. First:
  `python-fastapi`, evaluated on fixtures (2 rounds, 14 runs): a measurable
  benefit only on silent, post-training traps; loud breakage is already caught
  by the builder's own verify loop. No marker yet defines what counts as a stack
  skill; that is to be decided before a second one is added.
- **Re-verify `python-fastapi` against current releases — due 2027-03.** Its
  version facts were verified as of 2026-12-16 and go stale as the libraries
  it names release.

---

*Want something prioritized, or think a direction is wrong? Open an issue — challenging the plan is on-brand here.*
