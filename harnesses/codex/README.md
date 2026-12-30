# Nescio crew for Codex CLI

These files are a **generated Codex CLI translation of seven of the Nescio crew's
charters**. Claude Code is the reference harness: `agents/*.md` is the single
source of truth, and everything in `agents/` here is derived output that makes part
of the crew usable from OpenAI's Codex CLI. There is no orchestrator on Codex — you
drive the crew yourself (see [Using the agents without the orchestrator](#using-the-agents-without-the-orchestrator)).

**These agents have not been tested in a real Codex install.** They were written
against Codex's published agent-file schema, not run in Codex; the owner of this
repository has no Codex install. Expect to find problems, and see the provenance
stamp below before filing a bug.

Not affiliated with or endorsed by OpenAI or Anthropic; product names are used for identification only.

## Generated — do not edit by hand

Edit the Claude charter in `agents/*.md` (for the three builders, edit
`agents/_src/tiers.md.tmpl` and run `python scripts/render_tiers.py`), then re-run:

```
python scripts/gen_codex_agents.py
```

`python scripts/gen_codex_agents.py --check` exits non-zero, with a diff, if the
committed files are stale. How each charter is translated is data, not code: it
lives in [`mapping.toml`](mapping.toml) next to this file. `harnesses/` is not
synced to derived Nescio instances, so generation runs from an upstream Nescio
checkout.

## Install

The generator never writes outside this repository; installing is a copy step you
run yourself. Run these from your Nescio checkout:

1. **Copy the agent files** into Codex's agent directory — `~/.codex/agents/` for
   every project, or `.codex/agents/` inside one project:

   ```
   mkdir -p ~/.codex/agents
   cp harnesses/codex/agents/*.toml ~/.codex/agents/
   ```

2. **Copy or symlink the skills** into `~/.agents/skills/`, where Codex looks for
   them. The charters refer to skills there (for example `modular-design`):

   ```
   mkdir -p ~/.agents/skills
   cp -r skills/* ~/.agents/skills/
   ```

3. **Tell the agents where your checkout is.** The charters call helper scripts and
   read memory files that live in this repository, and in the generated
   instructions those paths are written as `$NESCIO_HOME/scripts/...` and
   `$NESCIO_HOME/memory/...`. `$NESCIO_HOME` stands for the root of your Nescio
   checkout; set it in the shell you start Codex from:

   ```
   export NESCIO_HOME=<your Nescio checkout>
   ```

   The value `$NESCIO_HOME` is spelled in one line of `mapping.toml` (the
   `scripts/` and `memory/` substitutions) if you prefer another convention.

Steps that depend on Claude Code session transcripts (an agent's "last resort:
grep prior sessions" step) are skipped on Codex: the instructions say so where
they occur, because the transcript location they name is Claude Code's own.

## Model map

Every emitted agent carries a `model`, chosen by the tier of the Claude model its
charter declares. The map in force:

| Nescio tier | Codex model |
| --- | --- |
| complex | `gpt-6.3-astra` |
| standard | `gpt-6.2-sol` |
| simple | `gpt-6-luna` |

The map is editable in the `[models]` table of [`mapping.toml`](mapping.toml);
re-run the generator afterwards. Model IDs changed within 45 days between the
checks that produced this map, so expect to edit it. Delete a tier's key to emit
that tier's agents without `model`, so they inherit per Codex's resolution order
(the spawn value, then `[agents].default_subagent_model`, then the parent
session's model). `--model-complex`, `--model-standard` and `--model-simple`
override the map for one run.

## The seven agents

| Agent | Tier | Role |
| --- | --- | --- |
| `explore` | simple | Codebase search: finds files, patterns and relationships |
| `librarian` | standard | External documentation and open-source code search |
| `critic` | complex | Devil's advocate: challenges a plan before code is written |
| `reviewer` | complex | QA audit of implemented code; files a severity-ranked report |
| `builder` | complex | Implements one scoped task needing design judgment |
| `builder-standard` | standard | Implements a task needing one or two local decisions |
| `builder-simple` | simple | Implements a mechanical, unambiguous task |

## Read-only is advisory

`explore`, `librarian` and `critic` are instructed not to modify files, and
`reviewer` is instructed to modify no existing file and to create only its report
— because their Claude charters have no `Edit` tool. **Codex cannot enforce this
per agent: a Codex agent file has no tool-permission key, and a subagent inherits
the parent session's sandbox. The parent session's sandbox is the real control.**
If you need a hard guarantee that these agents cannot write, run Codex in a
read-only sandbox.

## Not emitted

Eleven charters are deliberately left out because they do not do their job on Codex.
Each is listed with the reason from `mapping.toml`:

- `orchestrator` — Its value is Agent() dispatch to the crew, which Codex has no equivalent of; on Codex you drive the crew yourself.
- `planner` — Its planning depends on Agent(explore, librarian) fan-out, which is lost on Codex.
- `qa-guard` — Its file boundary is enforced by the check_file_guard PreToolUse hook, which Codex cannot run; emitting it would ship the rule without its enforcement.
- `advisor` — Not in the v1 subset: its design advice overlaps critic and the builder tiers' own design step on Codex.
- `doc-researcher` — Not in the v1 subset: it exists to feed doc-writer, which is not emitted either.
- `doc-writer` — Not in the v1 subset: it consumes doc-researcher's findings, and its documentation-only file boundary cannot be enforced per agent on Codex.
- `scout` — Not in the v1 subset: it is a pre-planning step for planner, which is not emitted.
- `test-writer` — Not in the v1 subset: the builder tiers already test-cover their own changes, and its test-directories-only boundary cannot be enforced per agent on Codex.
- `ui-auditor` — Not in the v1 subset: dispatched only from the orchestrator's VERIFY phase, which Codex does not have.
- `validator` — Not in the v1 subset: it reviews planner's plans, and planner is not emitted.
- `vision` — Not in the v1 subset: it keeps large media out of the orchestrator's context, and there is no orchestrator on Codex.

## What does not come across

- **Hooks.** The learning-loop and nudge hooks read Claude Code's hook input and
  session transcripts; without them the crew loses learning cadence, not safety.
  The two guardrail hooks are `check_file_guard`, which protects `qa-guard`'s file
  boundary, and `planner_spawn_guard`, which limits `planner` to spawning `explore`
  and `librarian`. Neither `qa-guard` nor `planner` is emitted, so those two
  rules lose nothing. A third guardrail, `pr_qa_gate`, blocks PR creation until
  the `reviewer` has recorded a passing verdict. `reviewer` is emitted, but Codex
  has no hooks, so **Codex is not gated**: asking `reviewer` to audit before you
  open a PR is a rule in prose only.
- **Dispatch.** The orchestrator's `Agent()` calls have no Codex equivalent. Codex
  spawns subagents from natural-language requests; it documents no structured
  dispatch call.
- **The GitHub Action.** It is built on Claude Code's action and is Claude-only.
- **Tool names.** The charters still describe their work in Claude Code's tool
  vocabulary (`Read`, `Grep`, `Bash`, ...). Codex agent files carry no tool list,
  so each agent uses whatever tools the Codex session provides; the Claude tool
  list is kept in each file's header comment for provenance only.

## Provenance

verified_against (copied from `mapping.toml`):

- codex_cli_version: docs not version-pinned; latest release rust-v0.177.4
- doc_url: https://developers.openai.com/codex/subagents
- date_verified: 2026-12-14
- note: if Codex rejects these files the schema moved — re-verify before filing a bug. The docs were read through a summarising fetch tool, so the source quotes are as that tool returned them, not raw HTML.

If Codex rejects these files the schema moved — re-verify before filing a bug.

## Using the agents without the orchestrator

On Claude Code the orchestrator picks agents and tiers for you. On Codex you do that
yourself, in this order, by asking Codex in plain language to spawn the agent by
name (Codex documents spawning as natural-language requests; this has not been
tried here):

1. **Research.** Ask `explore` where things live in the code, and `librarian` for
   what an external library's documentation says. Both are read-only, and running
   several in parallel is fine.
2. **Challenge the plan.** For high-stakes work, once you have a plan, ask `critic`
   to attack it before any code is written: it returns ranked challenges and a
   verdict.
3. **Pick the builder tier that matches the task.** `builder-simple` when the
   pattern to copy is already named and there is no decision to make;
   `builder-standard` when one or two local decisions are needed; `builder` for
   architectural decisions or cross-system impact. Give the builder one scoped task
   and the facts `explore` and `librarian` found — a builder reports back as
   COMPLETE, PARTIAL or BLOCKED, and a BLOCKED report names the decision you have
   to take.
4. **Review.** Ask `reviewer` to audit the change. It files a dated report
   (by default under `docs/reports/`) and does not touch the code.

Worked example — adding a `--json` flag to a report command:

1. "Spawn `explore` to find where the `report` command parses its arguments and
   prints its output, and which tests cover it." It lists the files and the test
   that pins the current output.
2. Optionally, "Spawn `critic` to challenge the plan to add a flag instead of a
   new subcommand" before any code is written.
3. The change is one new flag following an existing flag's pattern, so you pick
   `builder-standard`: "Spawn `builder-standard` to add `--json` to `report`,
   following how `--format` is parsed in the file `explore` found, with a test."
4. "Spawn `reviewer` to audit the diff for regressions in the default output." It
   writes `docs/reports/<date>-report-json.md`.
