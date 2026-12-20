---
name: nescio-adr-0008-claude-code-is-the-reference-harness
description: Claude Code stays the reference harness and `agents/` stays Claude-shaped; other harnesses get generated, curated, path-substituted artefacts under `harnesses/<target>/` that carry a provenance stamp, admit read-only is advisory, and whose drift guard is best-effort rather than PR-blocking.
type: adr
status: proposed
---

# ADR 0008: Claude Code is the reference harness; other harnesses get generated artefacts

## Status

Proposed. Supersedes nothing.

**Does not disturb [ADR 0001](0001-no-agent-frameworks-in-nescio.md).** No
dependency is added. Codex agent files are TOML; the stdlib reads TOML
(`tomllib`) but cannot write it, so the generator emits it by hand and the tests
read it back with `tomllib`. ADR 0001's rule that harness *experimentation*
lives elsewhere is untouched: nothing here builds or wraps an agent loop. It
emits configuration for someone else's loop, which is what Nescio already does
for Claude Code.

**Follows [ADR 0006](0006-lint-suppressions-are-documentation.md)**: the
generator reaches its sibling modules with the `sys.path.insert`-then-import
pattern recorded there.

**Leaves these unchanged:** `agents/` (charters, model IDs, tool names, the
`agents/_src/` template), `install.py`, `settings.json`, `hooks/`,
`github-action/`, root `CLAUDE.md`, and the required `tests` CI job's gate
behaviour: that job runs only hermetic generator tests, which do not read the
real charters or `mapping.toml`, so a charter or mapping edit cannot red it.

## Context

Nescio is a configuration distribution for Claude Code. It is also open source,
and nothing in the README or the docs site said what a user of another harness
could take from it. This ADR exists because that question will keep coming
back as "please support harness X", and each request needs an earlier decision
to argue against.

The question was put to the owner on 2026-10-30, and the answer set the scope:
the owner stays on Claude Code, Claude Code remains the reference harness, and
the goal is to make the repository **approachable** for people on other
harnesses, not full multi-vendor support. Running local models is a separate
project and out of scope here. The first target is OpenAI's Codex CLI, because
it is the closest peer: one agent file per role, a per-agent `model`, the open
Agent Skills format, and `AGENTS.md`.

The change set this ADR covers:

- a "Using Nescio outside Claude Code" section in `README.md` and a fuller page
  on the docs site;
- `AGENTS.md`, a contributor brief for agents working *on* this repository. It
  is standalone, and `CLAUDE.md` does not import it, because root `CLAUDE.md` is
  a user template that `install.py` composes into the installer's global
  `~/.claude/CLAUDE.md`. An import there would put contributor instructions in
  every installer's global brief;
- `scripts/gen_codex_agents.py`, which renders a subset of charters into Codex
  CLI agent TOML under `harnesses/codex/agents/`, configured by
  `harnesses/codex/mapping.toml`, plus a drift test.

### What actually couples Nescio to Claude Code

The coupling is uneven, and the decisions below follow where it sits:

- **Portable as-is:** `skills/` (the open `SKILL.md` format), `memory/` (plain
  markdown), `commands/` prose, and MCP servers.
- **Format translation:** agent frontmatter (Claude model IDs, Claude tool
  names), hard-coded `~/.claude/…` paths in several charter bodies, the
  permission syntax in `settings.json`, and the install targets.
- **Harness capability:** the orchestrator's literal
  `Agent(subagent_type: …, prompt: …)` dispatch blocks (13 in
  `agents/orchestrator.md`), the planner's `Agent(explore, librarian)` fan-out,
  the hooks, and the GitHub Action (`anthropics/claude-code-action`). This is
  the real lock-in. A format converter cannot remove it, because the target
  harness does not have the capability.

### What Codex offers, and how sure we are

The Codex agent surface was checked twice against OpenAI's documentation, on
2026-10-30 and again on 2026-12-14. Neither check could run Codex: **the owner
does not have Codex CLI installed.** The documented facts are:

- an agent is one TOML file in `~/.codex/agents/` or a project's
  `.codex/agents/`, with the required keys `name`, `description` and
  `developer_instructions` and an optional `model`;
- there is **no per-agent tool allowlist**, and `sandbox_mode` and
  `approval_policy` are inherited from the parent session rather than set per
  agent;
- an unset `model` resolves from the spawn value, then the
  `[agents]` default, then the parent's model;
- user skills live in `~/.agents/skills`;
- subagent dispatch is natural language only, with no structured primitive.

The docs carry no version pin. The latest release at the second check was
`rust-v0.177.4`, and the page text came through a summarising fetch tool, so the
quotes are what that tool returned rather than raw HTML. **The documented model
IDs changed between the two checks**, which were 45 days apart: `gpt-6.1-sol`
disappeared, `gpt-6.2-sol` appeared, and `gpt-6.3-astra` gained an ID string.
Decision 10 is shaped by that change.

## Decision

### 1. Claude Code is and stays the reference harness, and `agents/` is the single source

`agents/` keeps Claude model IDs, Claude tool names and Claude frontmatter. It
is what the crew runs on, what `tests/test_agent_definitions.py` validates, and
what `install.py` links into `~/.claude`. The source chain runs one way:

```
agents/_src/tiers.md.tmpl
   └─(scripts/render_tiers.py)─> agents/*.md            reference harness: Claude Code
        └─(per-harness generator)─> harnesses/<target>/  generated, best-effort
```

**A harness generator reads only the rendered top-level `agents/*.md`.** It
never reads `agents/_src/` or the template, and it refuses to run while a
rendered builder charter is stale against its template. Two generators chained
through one rendered layer can drift in one place only. A generator that also
read the template could disagree with the renderer about what a builder charter
says.

### 2. Other harnesses get generated artefacts, never hand-maintained forks

A parallel, hand-edited crew per harness drifts from the source on the first
charter edit nobody remembers to copy. So every non-Claude artefact is
**generated** from `agents/*.md` and committed under `harnesses/<target>/`.
That root is **not on `FRAMEWORK_PATHS`** (`scripts/sync_from_upstream.py`), so
it does not reach derived instances. A themed instance renames charters, and a
synced mirror keyed by functional name would fail its own parity test there.
`scripts/` is synced, so a derived instance gets the generator without
`harnesses/codex/mapping.toml`. In that case the generator exits 2 with a plain
message and no traceback.

**Every artefact goes through a per-harness substitution pass. No emitted
artefact may instruct a path or a dispatch form that the target harness does
not have.** Copied verbatim, a `~/.claude/…` line is a confidently wrong
instruction on Codex. An ordered `[substitutions]` table in the mapping file
rewrites each path class in all its spellings (`~/.claude/`, `$HOME/.claude/`,
bare `.claude/`):

| Claude-side | Codex-side | Why |
|---|---|---|
| `~/.claude/skills/` | `~/.agents/skills/` | Codex's documented user skills directory |
| `~/.claude/scripts/` | `$NESCIO_HOME/scripts/` | on Claude Code this is `install.py`'s symlink into the checkout; on Codex the checkout is the only copy |
| `~/.claude/memory/` | `$NESCIO_HOME/memory/` | same: a symlink into the checkout |
| `~/.claude/projects/…` | a fixed phrase: Claude Code session transcripts are not available on Codex, so skip this step | Claude Code's transcript store; any Codex equivalent is unverified, and every use of it is a last-resort step |

**`$NESCIO_HOME` is a new convention**, introduced here. No `NESCIO_*` variable
existed before. The Codex user exports it to point at their checkout. Its
spelling is one editable value in the mapping file, not code.

**A `.claude/` that survives the table is a generator error naming the charter
and line.** It is never emitted and never silently dropped, so a new path class
in a future charter fails loudly instead of shipping wrong. The same rule covers
dispatch: a charter body that mentions the orchestrator gets a short injected
note. It says Codex has no orchestrator, so the user drives the crew and plays
any role the charter names that is not among the Codex agents.

### 3. A generated target carries a curated subset, not the roster

A charter is emitted only if it still does its job **with no `Agent()` dispatch
and no hooks**. For Codex, seven charters qualify: `explore`, `librarian`,
`critic`, `reviewer`, `builder`, `builder-standard` and `builder-simple`.

- `orchestrator` is excluded while its `Agent()` dispatch cannot be rendered
  truthfully, because that dispatch is its whole value. `planner` is excluded
  for the same reason: its work depends on `Agent(explore, librarian)` fan-out.
- **A charter whose boundary is enforced by a hook is not emitted to a harness
  that cannot run that hook.** Today that is `qa-guard`, whose file boundary is
  enforced by the `check_file_guard` PreToolUse hook. Emitting it would ship the
  rule without the enforcement, and a reader would have no way to tell.

The subset is declared in the mapping file as `[emit]`. **All ten other
charters are listed in `[exclude]`, each with a one-line reason.** A charter on
disk that appears in neither table is reported as unclassified, so a new charter
is flagged and never silently dropped. Widening the subset is a reviewed edit to
the mapping file, not a code change. A future harness that *does* have
structured dispatch, or can run the guard hook, re-opens the relevant exclusion
on that harness only.

### 4. Hooks and the GitHub Action stay Claude-only

There are two kinds of hook, and they warrant different treatment:

- **The learning-loop and nudge hooks** (`hooks/record_stop.py`, and
  `hooks/harvest_nudge.py`, which also runs the dream and memory-trigger
  reminders) parse Claude Code's hook stdin and transcript JSONL. Without them
  the learning loop runs less often. Nothing becomes less safe.
- **`hooks/check_file_guard.py` is a real guardrail.** It is a PreToolUse hook
  that denies the CI-gate agent `qa-guard` edits to the files that define the
  checks. That is exactly why Decision 3 excludes `qa-guard`. Its charter is not
  shipped unguarded, so nothing emitted for Codex loses protection. *(Note
  2026-12-16: a second guardrail has since landed. `hooks/planner_spawn_guard.py`
  is a PreToolUse hook that denies `planner` spawning any subagent except
  `explore` and `librarian`. `planner` is excluded from the Codex set too, so the
  same reasoning holds.)*

Porting hooks is out of scope. Each harness has its own hook events and session
format, and the transcript parsing would need re-deriving per harness. The
GitHub Action stays on `anthropics/claude-code-action`.

### 5. No backend swap through `ANTHROPIC_BASE_URL`

One way to get "other models" without touching the crew is to keep Claude Code
and point `ANTHROPIC_BASE_URL` at a gateway (LiteLLM, claude-code-router) or at
a vendor's Anthropic-compatible endpoint. **Rejected**, for two reasons:

- **Fidelity.** The crew relies on agentic tool use: parallel tool calls,
  per-agent model tiers and long tool loops. Through a translation layer, the
  quality of tool calls, parallel dispatch and prompt caching is not guaranteed.
  The likeliest failure is that a charter is followed less faithfully and
  nothing reports it. The crew's refusal behaviour ("I don't know" is a valid
  answer) is set by its prompts, and how well another model honours it has not
  been measured. That measurement is a separate eval, not something this ADR
  can assume.
- **Terms and support.** Pointing Claude Code at a model it was not built for
  is an unsupported configuration. Whether a given provider or gateway permits
  it depends on that provider's terms, which this ADR has not reviewed. A
  repository should not document, as a supported path, a setup that may breach
  someone's terms.

It also does not serve the audience this work is for. A Codex user does not
want Claude Code running another model; they want Nescio in Codex.

### 6. Harness install paths stay out of `install.py` for now

`install.py` is 1114 lines, well over the 400-line tripwire, and installs into
`~/.claude` specifically. Teaching it a second harness would need an extraction
first. So the generator owns its output instead: `--out` defaults to the
in-repo `harnesses/codex/agents`, never a path under the user's home, and it
supports `--dry-run` and `--check`. Installing is a documented copy step. No run
can overwrite a real Codex configuration. This is **deferred, not rejected**:
when a second generated harness exists, or install requests become routine,
extract `install.py`'s Claude-specific targets first and add harness targets
after.

### 7. The accepted cost: committed output for GitHub browsability; drift is best-effort, not PR-blocking

The generated files are committed, so a Codex user can read them on GitHub
without running Python, and the parity test has something to compare against.
The drift test and `gen_codex_agents.py --check` run in the **non-required
`docs-tests` job**, never in the required `tests` job. `main` requires only
`tests`. Spending that gate on a best-effort, untested mirror that one command
can regenerate would let any charter edit block an outside contributor's merge.
That includes a template edit that re-renders the builders, made by someone who
has never used Codex.

The price is stated plainly: **the committed Codex output can be stale on
`main` between a charter edit and the next regeneration.** The scheduled and
push-to-`main` runs of `docs-tests` report the staleness. They do not stop it.

### 8. Generated artefacts carry a provenance stamp, and ship untested against a real install

Every generated target records what its schema was checked against. The record
is a `verified_against` block in the mapping file, reproduced as a comment in
every emitted file and in the target's README. For Codex it says: docs not
version-pinned; latest release `rust-v0.177.4`; verified 2026-12-14; the doc
URL; and the fact that the quotes came through a summarising fetch. It also
carries the line *"if Codex rejects these files the schema moved — re-verify
before filing a bug"*. The generator fails if the block is missing or
incomplete.

**The generated agents have not been tested in a real Codex install**, and
every user-facing artefact says so. They also say the project is not affiliated
with or endorsed by OpenAI or Anthropic. The stamp turns "this broke" into "the
schema moved after date D", which is a report someone can act on.

### 9. Read-only is advisory where the harness cannot enforce it per agent

On Claude Code, a charter without `Edit` in its `tools:` list cannot edit
files. Codex has no per-agent tool key, and its sandbox is inherited from the
parent session. So **read-only on Codex is an instruction, not enforcement.**
The generator derives "read-only" from the Claude `tools:` line, not from a
hard-coded list: **no `Edit` means read-only.** It injects one of two
instructions at the top of `developer_instructions`:

- no `Edit` and no `Write` (`explore`, `librarian`, `critic`): *you must not
  modify, create or delete any file*;
- no `Edit` but `Write` (today only `reviewer`, which writes its report file):
  *you must not modify existing files; the only file you may create is the
  report your charter describes*.

The emitted header, the target README, the docs page and this ADR all say the
same thing: the real control is the parent session's sandbox, which the user
sets. Claude tool names are kept in the header comment as provenance and are
never emitted as keys, because no such key exists to emit.

### 10. Tier→model maps only documented target IDs, from an editable mapping file

Generators map **tiers**, not models. An explicit table, not a prefix rule,
sends every ID in `ALLOWED_MODELS` to a tier. That includes the superseded IDs
kept for one-line reverts: `claude-opus-*` → complex, `claude-sonnet-*` →
standard, `claude-haiku-*` → simple. An unrecognised Claude ID is an error, not
a silent default.

Each tier maps to a model ID **only if the target harness documents one**. As
verified on 2026-12-14, Codex documents all three: **complex → `gpt-6.3-astra`,
standard → `gpt-6.2-sol`, simple → `gpt-6-luna`.** The map lives in the
mapping file's `[models]` table, overridable per run with `--model-complex`,
`--model-standard` and `--model-simple`. It sits in data, not code, because
**the documented IDs changed between two checks 45 days apart**: the October
mapping (`gpt-6.1-sol`, with no documented middle tier) was wrong by December.

**A tier with no documented ID omits the `model` key**, so the agent inherits
the session model through the harness's own resolution order. Inventing a
plausible ID would emit a file that fails at spawn time, or worse, runs on a
model nobody chose. Claude `effort:` is not mapped to `model_reasoning_effort`
in v1, because Codex's set of accepted values is not documented as a complete
list.

## Consequences

**How a future "support harness X" request is judged.** This is the main reason
the ADR exists. A proposal for a new target should arrive as:

1. a generator that reads the rendered `agents/*.md`;
2. a substitution map that leaves no `.claude/` path unmapped;
3. a subset chosen by Decision 3's two tests (dispatch, and hook-enforced
   boundaries);
4. a provenance stamp;
5. committed output under `harnesses/<x>/` with a drift test outside the
   required job;
6. a documented tier→model map.

A request that cannot meet one of these, such as a harness with no per-agent
file at all, is an argument with this ADR and should say so. It should not
quietly route around it.

**Positive.** A Codex user gets seven generated agents and a truthful list
of what does not transfer. They can read the artefacts on GitHub without
running anything. Claude Code users and contributors see no change: `agents/`,
`install.py`, the hooks and the required CI gate are untouched. Every known way
an emitted file could be wrong is caught by the generator or the parity test.
Unmapped paths, unknown model IDs and a missing stamp fail at generation time;
stale renders fail `gen_codex_agents.py --check`; an unclassified charter makes
the generator warn (exit 0) and fails the `harnesses/` parity test.

**Negative: the mirror can lag.** This is Decision 7's accepted cost. A
contributor who edits a charter and does not regenerate leaves stale Codex
output on `main` until someone runs one command.

**Negative: read-only is advisory.** If a Codex user runs the session with a
writable sandbox, `explore` can write files if the model ignores its
instruction. The docs say so. The ADR cannot fix it, because the capability
does not exist in the target.

**Negative: nothing here has run in Codex.** The schema evidence is two doc
reads through a summarising fetch. The first real user may find a problem
neither read could show. The stamp and the untested disclosure are the
mitigation.

**Negative: a second convention to keep.** `$NESCIO_HOME` exists only for
generated targets. A future charter that needs another `~/.claude/` path class
must add a row to every target's substitution table. The generator error
makes the omission visible, but the row still has to be written.

**To re-verify:** the Codex model IDs, required keys, agent and skills
directories, and the parent-inherited sandbox. Re-check before trusting the
stamp's date. The IDs have already moved once.

## Alternatives rejected

| Option | Verdict |
|---|---|
| **Hand-maintained crew per vendor** | Rejected. Guaranteed drift, and every charter edit becomes N edits. Decision 2. |
| **Neutralise `agents/`**: harness-neutral `tier:` and capability-named tools, with Claude Code also generated | Rejected for now. It would demote the reference harness to a generated target and rewrite `tests/test_agent_definitions.py`, the theme machinery and `render_tiers.py` for an audience that today has one target. It becomes worth reconsidering once several generated harnesses all need the same neutral layer. |
| **Emit the whole roster** | Rejected. The orchestrator and planner would instruct dispatch Codex does not have, and `qa-guard` would ship without its guard. Decision 3. |
| **Backend swap via `ANTHROPIC_BASE_URL`** | Rejected for fidelity and terms reasons. Decision 5. |
| **Generate on demand and commit nothing** | Rejected. A Codex user would need Python and a checkout just to see what they would get, and the parity test would have nothing to compare against. Committing costs a mirror that can lag, which Decision 7 accepts. |
| **Run the drift test in the required `tests` job** | Rejected. It taxes every contributor's merge to protect a best-effort mirror. Decision 7. |
| **Teach `install.py` to install Codex agents** | Deferred. `install.py` needs extraction first. Decision 6. |
| **Map Claude tool names to Codex keys, or emit `sandbox_mode` per agent** | Rejected. Codex documents no such per-agent keys, so emitting them would fake enforcement. Decision 9. |
| **Guess a model ID for an undocumented tier** | Rejected. A guessed ID fails at spawn or runs on a model nobody chose. Omit the key and inherit. Decision 10. |
| **`CLAUDE.md` imports `AGENTS.md` as the single brief** | Rejected. Root `CLAUDE.md` is composed into each installer's global brief, which is the wrong audience for contributor rules. `AGENTS.md` stays standalone. |
