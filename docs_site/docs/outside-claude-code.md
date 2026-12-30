# Using Nescio outside Claude Code

Nescio is built for Claude Code, and Claude Code is the reference harness: it is
the one the crew is written, run and tested against. If you work in another
harness, some of Nescio transfers unchanged, some needs translation, and some is
Claude Code-specific. For OpenAI's Codex CLI there is a generated, best-effort
translation of part of the crew. This page says what you get and what you do not.

Not affiliated with or endorsed by OpenAI or Anthropic; product names are used for identification only.

!!! warning "Untested in a real Codex install"
    The generated Codex agents have **not been tested in a real Codex install**.
    They were written against Codex's published agent-file schema, not run in
    Codex; the owner of this repository has no Codex install. Expect to find
    problems.

## What transfers

| Category | What's in it |
| --- | --- |
| Transfers as-is | `skills/` (the open Agent Skills `SKILL.md` format), `memory/` (plain markdown), `commands/` prose, MCP servers (Serena is a generic MCP server, not Claude-only) |
| Needs translation | Agent charters (frontmatter pins Claude model IDs and Claude tool names; several charters also hard-code `~/.claude/` paths), `settings.json`'s permissions syntax, the install targets (`install.py` writes into `~/.claude`), `CLAUDE.md` to the other harness's own brief file |
| Claude Code only | The hooks, the orchestrator's `Agent()` dispatch, and the GitHub Action (`anthropics/claude-code-action`) |

### Hooks

There are two kinds of hook, and they warrant different treatment.

- **The learning-loop and nudge hooks** (`hooks/record_stop.py`, and
  `hooks/harvest_nudge.py`, which also runs the dream and memory-trigger
  reminders) parse Claude Code's hook stdin and transcript JSONL. Without them
  the learning loop runs less often. Nothing becomes less safe.
- **Three PreToolUse hooks are real guardrails.** `hooks/check_file_guard.py`
  denies the CI-gate agent `qa-guard` edits to the files that define the checks.
  `hooks/planner_spawn_guard.py` denies `planner` spawning any subagent except
  `explore` and `librarian`. Neither guarded agent, `qa-guard` or `planner`, is
  emitted for Codex, so those two rules lose nothing. The third,
  `hooks/pr_qa_gate.py`, is different: it blocks PR creation until the
  `reviewer` has recorded a passing verdict, and the `reviewer` **is** emitted
  for Codex. Codex has no hooks, so there the gate does not exist and
  reviewing before a PR is a rule in prose only.

Porting hooks is out of scope.

## The Codex agents

`scripts/gen_codex_agents.py` renders a curated subset of seven charters into
Codex CLI agent files (TOML) in `harnesses/codex/agents/`. `agents/*.md` stays the
single source of truth; the Codex files are derived output and are never edited by
hand.

| Agent | Tier | Role |
| --- | --- | --- |
| `explore` | simple | Codebase search: finds files, patterns and relationships |
| `librarian` | standard | External documentation and open-source code search |
| `critic` | complex | Devil's advocate: challenges a plan before code is written |
| `reviewer` | complex | QA audit of implemented code; files a severity-ranked report |
| `builder` | complex | Implements one scoped task needing design judgment |
| `builder-standard` | standard | Implements a task needing one or two local decisions |
| `builder-simple` | simple | Implements a mechanical, unambiguous task |

### Not emitted

Eleven charters are left out because they do not do their job on Codex. Three are
worth calling out:

- **`orchestrator`**: its value is `Agent()` dispatch to the crew, which Codex has
  no equivalent of. On Codex you drive the crew yourself (see below).
- **`planner`**: its planning depends on `Agent(explore, librarian)` fan-out, which
  is lost on Codex, and its spawn restriction is enforced by a Claude Code hook.
- **`qa-guard`**: its file boundary is enforced by the `check_file_guard` hook,
  which Codex cannot run. Emitting it would ship the rule without its enforcement.

The other eight (`advisor`, `doc-researcher`, `doc-writer`, `scout`, `test-writer`,
`ui-auditor`, `validator`, `vision`) are not in the first subset; each overlaps an
emitted agent, feeds an agent that is not emitted, or relies on a file boundary
Codex cannot enforce per agent. `ui-auditor` is dispatched only from the
orchestrator's VERIFY phase, which Codex does not have. The reason for each is
in [`harnesses/codex/mapping.toml`](https://github.com/noctua84/nescio-ai/blob/main/harnesses/codex/mapping.toml).

### Read-only is advisory

`explore`, `librarian` and `critic` are instructed not to modify files, and
`reviewer` is instructed to modify no existing file and to create only its report,
because their Claude charters have no `Edit` tool. Codex cannot enforce this per
agent: a Codex agent file has no tool-permission key, and a subagent inherits the
parent session's sandbox. **The parent session's sandbox is the real control.** If
you need a hard guarantee that these agents cannot write, run Codex in a read-only
sandbox.

## Set up on Codex

Run these from a clone of the Nescio repository. Nothing here writes outside the
clone until you run the copy steps yourself.

1. **Generate the agents.** The committed files are usually current;
   `python scripts/gen_codex_agents.py --check` tells you. Regenerate after you
   change a charter or the mapping, or when the check reports drift:

    ```bash
    python scripts/gen_codex_agents.py
    ```

    `--dry-run` lists what would be emitted and excluded without writing, and
    `--check` exits non-zero, with a diff, if the files in `--out` are stale.
    `--out <dir>` renders somewhere other than `harnesses/codex/agents`.

2. **Copy the agent files** into Codex's agent directory, `~/.codex/agents/` for
   every project or `.codex/agents/` inside one project:

    ```bash
    mkdir -p ~/.codex/agents
    cp harnesses/codex/agents/*.toml ~/.codex/agents/
    ```

3. **Copy or symlink the skills** into `~/.agents/skills/`, where Codex looks for
   them:

    ```bash
    mkdir -p ~/.agents/skills
    cp -r skills/* ~/.agents/skills/
    ```

4. **Tell the agents where your checkout is.** The charters call helper scripts and
   read memory files that live in the repository; in the generated instructions
   those paths are written as `$NESCIO_HOME/scripts/...` and
   `$NESCIO_HOME/memory/...`. Set it in the shell you start Codex from:

    ```bash
    export NESCIO_HOME=<your Nescio checkout>
    ```

Steps that depend on Claude Code session transcripts are skipped on Codex; the
instructions say so where they occur.

### Model map

Every emitted agent carries a `model`, chosen by the tier of the Claude model its
charter declares.

| Nescio tier | Codex model |
| --- | --- |
| complex | `gpt-6.3-astra` |
| standard | `gpt-6.2-sol` |
| simple | `gpt-6-luna` |

Edit the `[models]` table in `harnesses/codex/mapping.toml` and re-run the
generator, or override one run with `--model-complex`, `--model-standard` and
`--model-simple`. Model IDs changed within 45 days between the checks that
produced this map, so expect to edit it. Delete a tier's key to emit that tier's
agents without `model`, so they inherit the session's model.

## What you do instead of the orchestrator

On Claude Code the orchestrator picks agents and tiers for you. On Codex you do
that yourself, by asking Codex in plain language to spawn the agent by name
(Codex documents spawning as natural-language requests; this has not been tried
here).

1. **Research.** Ask `explore` where things live in the code, and `librarian` what
   an external library's documentation says. Both are read-only, and running
   several in parallel is fine.
2. **Challenge the plan.** For high-stakes work, once you have a plan, ask `critic`
   to attack it before any code is written: it returns ranked challenges and a
   verdict.
3. **Pick the builder tier that matches the task.** `builder-simple` when the
   pattern to copy is already named and there is no decision to make;
   `builder-standard` when one or two local decisions are needed; `builder` for
   architectural decisions or cross-system impact. Give the builder one scoped task
   and the facts the research found. A builder reports back as COMPLETE, PARTIAL
   or BLOCKED, and a BLOCKED report names the decision you have to take.
4. **Review.** Ask `reviewer` to audit the change. It files a dated report and
   does not touch the code.

## Provenance

The generated files record what they were checked against:

- Codex CLI version: docs not version-pinned; latest release rust-v0.177.4
- Schema source: [Codex subagents documentation](https://developers.openai.com/codex/subagents)
- Date verified: 2026-12-14
- The docs were read through a summarising fetch tool, so the source quotes are as
  that tool returned them, not raw HTML.

If Codex rejects the files, the schema has probably moved: re-verify before
filing a bug.

## Support level

Claude Code is the reference harness. Other harnesses are best-effort generated
output, not a parallel hand-maintained crew, and the drift check that keeps the
Codex files current runs in a non-required CI job, so it does not block a pull
request. The positioning is recorded in
[ADR 0008](https://github.com/noctua84/nescio-ai/blob/main/memory/repo/nescio/adr/0008-claude-code-is-the-reference-harness.md).
Contributors working on this repository from another harness should read
[`AGENTS.md`](https://github.com/noctua84/nescio-ai/blob/main/AGENTS.md), and the
Codex install notes live in
[`harnesses/codex/README.md`](https://github.com/noctua84/nescio-ai/blob/main/harnesses/codex/README.md).
