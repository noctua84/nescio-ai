# NescioAI

[![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue.svg)](pyproject.toml)
![Platform: Windows | macOS | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![tests](https://github.com/noctua84/nescio-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/noctua84/nescio-ai/actions/workflows/tests.yml)

> *"I know that I do not know."*
>
> An agent crew for Claude Code that says **"I don't know"** — and argues with
> itself before it argues with you.

NescioAI (**Nescio** for short — Latin *"I do not know,"* the Socratic starting
point of real knowledge) is a portable, version-controlled configuration for
[Claude Code](https://claude.com/claude-code): a crew of specialized agents, a
memory that grows over time, and a learning loop. Built for software development
with a security edge.

*Status: 1.0 — the name and layout are settled; actively developed and in daily use.*

## What makes it different

Most agent setups optimize for always producing an answer. Nescio does two things
they don't:

- **Principled refusal.** *"I don't know / no competent path"* is a first-class,
  respected output. Agents refuse to fabricate a confident guess when they lack
  the basis, and the orchestrator won't relay a sub-answer it trusts less than its
  own read — no telephone-game hallucinations.
- **A built-in devil's advocate.** A dedicated `critic` agent red-teams a plan
  *before* it's built — blind spots, shaky premises, overlooked alternatives, and
  PII/legal exposure — in one bounded pass, and is free to conclude "the plan
  holds."

Together: an assistant with the humility to stop and the discipline to challenge
itself.

## The four C's

Nescio is organized around four dimensions of a useful AI operator:

- **Context** — what it knows about you, your repos, and your conventions: the
  `memory/` tree, grown and curated over time.
- **Connections** — the live data and tools it can reach (via Claude Code's MCP
  and tools) without being spoon-fed.
- **Capabilities** — what it can produce: multi-step work from a short phrase,
  run through the crew's lifecycle (triage → … → deliver).
- **Cadence** — when it acts on its own over time: the learning loop that turns
  sessions into durable memory. *(Unattended, autonomous action is on the
  roadmap, gated behind a readiness/autonomy dial.)*

## Quickstart

Requires [Claude Code](https://claude.com/claude-code) and Python 3.13+.

```bash
git clone <this-repo> ~/dev/nescio
cd ~/dev/nescio
python install.py               # any OS incl. Windows (prompts for settings + CLAUDE.md)
```

`install.py` symlinks the config Claude Code reads at user scope — `agents/`,
`skills/`, `memory/`, `commands/`, `hooks/`, `scripts/` — into `~/.claude`, then
asks two consent questions: how to integrate **`settings.json`** and
**`CLAUDE.md`**.

**`settings.json`** — a keyword (`full | minimal | skip`) **or a comma-list of parts** (`agent,permissions,plugins`):

- **full** — the whole `settings.json` (default agent + permissions + plugins) + hooks
- **minimal** — only `agent: orchestrator` (+ the learning-loop hooks)
- **skip** — change nothing
- **parts** — adopt a subset, e.g. `--settings agent,plugins` keeps your own permissions while adding the entrypoint and plugins (deep-merged; your other keys and allow-list are preserved)

It's written as a **real, merged file** in `~/.claude` (not a symlink): the chosen
keys win, your existing settings are preserved, and the hooks — which Claude Code
honors **only** in `~/.claude/settings.json` — are wired with absolute paths.

**`CLAUDE.md`** — `import | replace | skip`:

- **import** — your `~/.claude/CLAUDE.md` `@`-imports the framework's, keeping any
  instructions you already have (the recommended, non-destructive default)
- **replace** — symlink the framework's `CLAUDE.md` as your global (an existing one
  is backed up first)
- **skip** — leave `~/.claude/CLAUDE.md` untouched

`CLAUDE.md` is composed via Claude Code's `@path` import because only one
user-scope `CLAUDE.md` is read: **import** makes `~/.claude/CLAUDE.md` a real file
whose first line is `@<repo>/CLAUDE.md` (resolved live) with your own lines below.

(`~/.claude/settings.local.json` and `~/.claude/CLAUDE.local.md` are *not* read by
Claude Code, so the installer doesn't create them, and removes any left by older
versions.) Pass `--settings full|minimal|skip|<parts>` and `--claude-md import|replace|skip`
for an unattended install; re-runs are idempotent.

`install.py` is the single installer (pure standard-library Python, no
dependencies). On Windows, symlink creation needs **Developer Mode** (Settings >
Privacy & security > For developers) or an elevated terminal — the script says so
and changes nothing if it can't.

## The crew

| Agent | Role |
|-------|------|
| `orchestrator` | Coordinates the lifecycle (triage → discover → analyze → plan → execute → verify → deliver); delegates, never writes production code itself. |
| `scout` | Pre-plan completeness check — did we forget something specific to this task? Surfaces unstated requirements, edge cases, scope gaps, and hidden intent. |
| `planner` | Interviews for requirements and writes the work plan. |
| `validator` | Checks a plan is executable before work starts. |
| `builder` | Implements one scoped task from a plan — the complex/unclassified tier. Verifies before reporting. |
| `builder-standard` | Same contract as `builder`, for tasks the plan classifies `standard`; runs on Sonnet. |
| `builder-simple` | Same contract as `builder`, for mechanical tasks the plan classifies `simple`; runs on Haiku. |
| `test-writer` | Writes and extends tests against the intended interface; may not touch implementation files. |
| `qa-guard` | Discovers and runs the project's CI checks, fixing mechanical failures until they pass; may never edit the files that define the checks. |
| `advisor` | Read-only architecture/design advice for hard tradeoffs. |
| `ui-auditor` | Playtests a running web UI with Playwright (run through Bash, no MCP) and measures it against Figma values or reference images; image-only findings are labelled `approximate`. Read-only apart from its report and screenshots; starts and stops only its own dev server. Dispatched from VERIFY Step 2a. |
| `reviewer` | QA audit of implemented code — bugs, regressions, security, plan conformance and performance. Its recorded verdict gates PR creation. |
| `critic` | Devil's advocate — challenges the approach before it's built. |
| `librarian` | External docs / OSS research with cited sources. |
| `explore` | Fast codebase search. |
| `vision` | Reads media (PDFs, images, diagrams, screenshots) and returns the extracted data; read-only. |
| `doc-researcher` | Maps the existing docs — coverage, gaps, update targets; writes nothing. |
| `doc-writer` | Writes docs from `doc-researcher`'s findings; may not touch implementation files. |

Ten agents can write files, in two tiers. Six may also *edit* existing ones:
`builder` and its two tiers change production code with no declared limit, while
`test-writer`, `doc-writer` and `qa-guard` are held to their declared file
boundaries by their charters — tests only, docs only, and never the files that
define the CI checks. Frontmatter has no path-scoped form, so those boundaries
are prose, not enforcement. Four more may create files but not edit any:
`orchestrator`, `planner` (work plans under `.sisyphus/`), `reviewer` (its
audit report; it also records its verdict with `scripts/record_qa_verdict.py`,
in an untracked store under the git common dir) and `ui-auditor` (its report,
plus screenshots in an untracked `nescio-qa/ui/` store under the git common dir).
The remaining eight are read-only.

`ui-auditor` runs only against a synthetic seed: credentials are never stored or
printed, query strings are stripped and tokens redacted from anything it records.
It kills only the process tree of the dev server it started itself, by that PID.
When Figma quota runs out, the orchestrator falls back to reference images. Not in
v1: Figma MCP tools for the agent, a shipped capture helper, a verdict required by
the PR gate, Codex emission, non-web UIs, and retention or pruning of the screenshot store.

## Skills

On-demand capability modules under `skills/`, loaded by name when relevant. Nescio
ships a working set spanning development and security/compliance — e.g.
`secure-code-review`, `threat-model`, `vuln-assessment`,
`api-security-assessment`, the compliance suite (`soc2-report`, `iso27001-isms`,
`hipaa-assessment`, `pci-dss-assessment`, `compliance-gap-analysis`), plus
dev-workflow skills (`create-adr`, `repo-hygiene`, `handle-pr-comments`,
`gh-milestones-projects`, `dependency-pr-ci-fix`, `modular-design`,
`layered-api-design`) and prompt/agent-evaluation skills. Add your own by
dropping a `SKILL.md` into a new folder.

## Memory & the learning loop

**Memory** (`memory/`) is durable, on-demand knowledge — per-repo notes,
per-project notes, standing feedback, and a glossary — loaded only when relevant,
not into the always-on prompt. It ships here as *structure + templates + one
`EXAMPLE` note*; you fill it with your own learnings, which sync across your
machines through your own clone.

**The learning loop** captures session activity (a Stop hook writes a local
trail) and, via `/harvest-memory`, curates durable learnings into `memory/` with
source-precedence, contradiction resolution, and a de-duplication ledger. A
per-repo `readiness.md` summarises how recent harvested sessions have gone —
refreshed during `/harvest-memory`, and the input for a planned autonomy dial.

## Optional: the philosopher theme

The agent names above are functional on purpose. If you'd like personality, an
optional theme renames the thinker, builder and craft agents after Graeco-Roman
philosophers:

| functional | philosopher | why |
| --- | --- | --- |
| `planner` | `plato` | the Socrates → Plato → Aristotle lineage |
| `advisor` | `aristotle` | " |
| `critic` | `socrates` | " |
| `reviewer` | `pyrrho` | the skeptic |
| `ui-auditor` | `zeuxis` | the painter whose grapes fooled the birds — judged by whether the rendering matches the real thing |
| `builder` | `archimedes` | the engineer and craftsman — deliberately outside that lineage, which suits the agent that builds rather than reasons |
| `test-writer` | `euclid` | proofs, laid out step by step |
| `qa-guard` | `cato` | the censor, who checked what others shipped |
| `doc-researcher` | `callimachus` | catalogued the library of Alexandria |
| `doc-writer` | `cicero` | the prose stylist |

The two builder cost tiers follow `builder`, so twelve files are renamed in all:
the ten pairs above plus `builder-simple.md`→`archimedes-simple.md` and
`builder-standard.md`→`archimedes-standard.md`.

The remaining agents — `orchestrator`, `scout`, `validator`, `librarian`,
`explore`, `vision` — keep their functional names under both themes.

Apply it with `python scripts/apply_theme.py philosophers` (and
`python scripts/apply_theme.py functional` to revert). It renames the agent files,
frontmatter, and all cross-references; it's idempotent and reversible.
`--dry-run` prints what it would do without touching anything.

## Using Nescio outside Claude Code

**Claude Code is the reference harness and the only one with first-class
support.** If you work in another harness — Codex CLI, OpenCode, Qwen Code —
some of Nescio transfers unchanged, some needs translation, and some is
Claude Code-specific. The breakdown:

| Category | What's in it |
| --- | --- |
| Transfers as-is | `skills/` (the open Agent Skills `SKILL.md` format), `memory/` (plain markdown), `commands/` prose, MCP servers (Serena is a generic MCP server, not Claude-only) |
| Needs translation | Agent charters (frontmatter pins Claude model IDs and Claude tool names; several charters also hard-code `~/.claude/` paths), `settings.json`'s permissions syntax, the install targets (`install.py` writes into `~/.claude`), `CLAUDE.md` → the other harness's own brief file |
| Claude Code only | The learning-loop and nudge hooks (`hooks/record_stop.py`; `hooks/harvest_nudge.py`, which also runs the dream and memory-trigger reminders) parse Claude Code's hook stdin and transcript JSONL — their absence degrades the learning cadence, not safety. Three PreToolUse hooks are guardrails: `hooks/check_file_guard.py` denies the CI-gate agent `qa-guard` edits to the files that define the checks, `hooks/planner_spawn_guard.py` denies `planner` spawning any subagent except `explore` and `librarian`, and `hooks/pr_qa_gate.py` blocks PR creation until the `reviewer` has recorded a passing verdict (global, every agent; re-run `python install.py` to activate it). The first two guard agents that are not among the Codex agents; the `reviewer` is, but Codex has no equivalent of the PR gate, so there the reviewer-before-PR rule is prose only. The `ui-auditor` report is exempt from that gate and its verdict is not required by it in v1. Also: the orchestrator's `Agent()` dispatch, the GitHub Action (`anthropics/claude-code-action`) |

Claude Code keeps first-class support; other harnesses are served by
generated artefacts rather than a parallel, hand-maintained crew. For Codex
CLI, `scripts/gen_codex_agents.py` emits a curated subset of seven charters
(`explore`, `librarian`, `critic`, `reviewer`, `builder`, `builder-standard`,
`builder-simple`) into `harnesses/codex/agents/` — generated, but not yet
exercised in a real Codex install, and with no orchestrator: on Codex, you
drive the crew yourself. The Codex path is one command; see
[Using Nescio outside Claude Code](https://docs.nescio-ai.org/outside-claude-code/)
on the docs site for the walkthrough. `AGENTS.md` is the contributor brief for
agents working *on* this repository, separate from the `CLAUDE.md` the crew
itself reads.

Nescio is not affiliated with or endorsed by OpenAI or Anthropic; product
names are used for identification only.

## Prerequisites

- **Claude Code** and **Python 3.13+**.
- Recommended plugins (declared in `settings.json`, installed per machine):
  `superpowers` (skills used across workflows) and `typescript-lsp` /
  `pyright-lsp` (semantic code search for `explore`). No agent hard-depends on a
  plugin — the crew works without them.

### Optional: Serena semantic backend

The `code-navigation` doctrine works out of the box on Claude Code's native `LSP`
tool (TypeScript + Python, via the enabled plugins) — provided the language-server
binary is on your `PATH` (e.g. `pyright-langserver` for Python); enabling the
plugin does not install the server itself. If it's missing, the doctrine falls
back to text search and says so. For 40+ languages and symbol-level *editing* —
and to sidestep the `PATH` requirement, since it bundles its own servers via
`solidlsp` — connect [Serena](https://github.com/oraios/serena) as an optional MCP
server; it stays fully optional, and no agent depends on it.

Install once (`uv` required):

```bash
uv tool install -p 3.13 serena-agent
```

Register it at user scope, **memory-disabled** so it never competes with Nescio's
own `memory/` tree:

```bash
claude mcp add --scope user serena -- \
  serena start-mcp-server --context claude-code --mode no-memories --project-from-cwd
```

The equivalent `mcpServers` block is in [`serena.mcp.example.json`](serena.mcp.example.json).
This exposes only Serena's symbol navigation and symbol-safe editing tools; Claude
Code's own Read/Edit/Grep/shell continue to handle everything else. Serena's
JetBrains backend (paid, non-MIT) is not used.

## Keeping private data out

If you fork Nescio and fill `memory/` with real, work-specific knowledge, keep it
out of anything you publish: copy `scrub-terms.local.example` to
`scrub-terms.local` (gitignored), add your employer / repo / personal
identifiers, and run `python scripts/scrub_check.py` before pushing. The bundled
`scrub` CI workflow runs a secret/path baseline on every push.

## Keeping your instance in sync

Nescio is the framework's **source of truth for everything except your memory
records**. Your private instance keeps its own history and its own `memory/`, and
pulls *framework* updates from here by overlay — not by a git merge.

Why overlay and not `git pull`: your private instance and this repo have
**unrelated git histories** (a derived instance starts from its own `initial`
commit, not a fork of this one), so a merge isn't meaningful. Instead, a script
copies just the framework files across.

- **Update the framework.** Point the sync script at a checkout of this repo; it
  copies the framework paths (agents, skills, commands, hooks, scripts,
  `github-action/`, installer, examples) into your instance and mirrors any
  removals — **without ever touching `memory/`, `docs/`, your notes, or your
  instance config**:

  ```bash
  python scripts/sync_from_upstream.py --upstream /path/to/nescio-ai            # dry run
  python scripts/sync_from_upstream.py --upstream /path/to/nescio-ai --diff     # dry run + per-file content diff
  python scripts/sync_from_upstream.py --upstream /path/to/nescio-ai --apply    # perform
  python scripts/sync_from_upstream.py --upstream ... --apply --allow-deletes   # perform, deletions authorised
  ```

  Review the diff, then commit it in your instance like any other change.

- **Windows instance with CRLF framework files: refresh once.** Each synced
  directory carries its own `.gitattributes` (`* text=auto eol=lf`), so new
  checkouts get LF even under `core.autocrlf=true`. An *existing* instance does
  not heal itself: the sync treats CRLF and LF as equal and leaves unchanged
  files alone, and git does not re-check-out files when attributes change. If
  your framework files are still CRLF (a tier renderer error such as
  `malformed marker ... \r` is the usual sign), **commit the sync first** — this
  overwrites uncommitted changes inside those seven directories only (the rest
  of your working tree is untouched), so commit the sync and any edits there
  before running — then run once:

  ```bash
  git rm --cached -r -q agents skills commands hooks scripts github-action tests
  git checkout HEAD -- agents skills commands hooks scripts github-action tests
  ```

  Check it with `git ls-files --eol agents scripts | grep w/crlf`, which should
  print nothing.

- **Deletions need an explicit opt-in.** Additions and updates apply freely, but
  `--apply` refuses (exit 2, nothing written) when the plan deletes anything from
  your instance unless you pass `--allow-deletes`. Deletions are the only
  irreversible part of a sync: an added or updated file is recoverable from
  upstream by definition, while a deleted instance file may be untracked or
  gitignored and exist nowhere else. The plan therefore reports deletions in
  their own section with a count, and says how many of them git could not restore
  — on a real instance that number is the difference between "annoying" and
  "gone", and it is why reading the dry run is not enough on its own.

  The dry run is never gated; it is how you review the list before authorising
  it. There is deliberately no interactive prompt: a prompt makes the exit status
  depend on whether stdin is a terminal, and can block indefinitely when the tool
  is called programmatically.

- **Your memory stays private.** It lives only in your instance's own remote —
  the sync never reads or writes it, and you never push framework changes back to
  this public repo except deliberately, on a scrubbed branch (see *Keeping private
  data out* above).

- **The philosopher theme is rendered, not committed.** The framework ships the
  functional names; the [philosopher theme](#optional-the-philosopher-theme) is a
  local render step. The sync is theme-aware: when your instance is themed it
  materialises a temporary copy of upstream's crew, applies your theme to it, and
  compares against that — so a themed instance in step with upstream sees an empty
  plan, and `python scripts/apply_theme.py philosophers` afterwards is a no-op.
  The theme machinery (`apply_theme.py`, `_crew_common.py`, `_theme_common.py`)
  lives inside the synced `scripts/` allowlist too, so it arrives on the same
  one-pass delay the next bullet describes.

- **A change to the allowlist takes two syncs.** `scripts/` is itself one of the
  framework paths, so `--apply` overwrites the running copy of
  `sync_from_upstream.py` mid-run — Python already loaded the old code, so that
  run finishes against the old allowlist and only delivers the new script. If it
  warns that it replaced itself, run the sync again to pick up whatever the
  updated allowlist newly added.

## Guarding against orphaned commits

Implementer subagents occasionally commit while `HEAD` is detached: the commit
succeeds and prints a sha, but lands on *no branch* — so the controller's next
`git log <branch>` reports green for work that isn't there. The orchestrator
therefore verifies every reported commit itself rather than trusting the agent's
self-report:

```bash
python scripts/verify_commit_position.py <sha> <branch> --base origin/main
```

Exit 1 means the commit orphaned or `HEAD` is detached (with recovery
instructions); exit 2 means the check couldn't run; a stale base is a warning
only, never a failure.

A repo-local `pre-commit` hook that rejects detached-HEAD commits is a good
*complementary* guard, and you may want to adopt one **in your own project
repos** — [noctua84/holo-mind#5](https://github.com/noctua84/holo-mind/issues/5)
is a worked example. Nescio deliberately does **not** ship or enable it: the
installer only ever writes to `~/.claude`, never into your project repos, so
there is no delivery vehicle — and setting `core.hooksPath` globally would hijack
every repo on the machine and silently disable any repo's own `.git/hooks`, which
the framework's non-destructive charter rules out.

## Checking ROADMAP.md against GitHub

`ROADMAP.md` duplicates state GitHub owns — which issues are open, and which
milestone each belongs to — and it has drifted before. `check_roadmap_drift.py`
reconciles the two. It **never writes**: the bullets there are hand-written
editorial prose, deliberately shorter and clearer than the issue titles they
track, so the script reports and you decide.

```bash
# structure only — no network, no `gh`, no token
PYTHONPATH=scripts python scripts/check_roadmap_drift.py --offline

# the same, plus the live reconciliation against the issue tracker
PYTHONPATH=scripts python scripts/check_roadmap_drift.py
```

`--offline` runs the four checks that need nothing but the two files in this
repo: reference uniqueness, link well-formedness, the milestone tag vocabulary,
and that this README's roadmap summary has not acquired issue numbers of its
own. It is what to run without `gh`, and it never exits 2. The plain invocation
adds five reconciliation checks against GitHub.

Exit 0 is clean; 1 means the file and GitHub disagree; 2 means the check could
not run at all — `gh` missing, unauthenticated, or the API unreachable — which
is deliberately not the same answer as "clean", and the reason is named on
stderr rather than left as a traceback.

**Advisories print without failing.** An issue referenced in `ROADMAP.md` that
does not carry the `roadmap` label is reported with the exact `gh issue edit`
command that fixes it, and the run still exits 0: applying a label is GitHub
metadata no commit in this repo can carry, so failing there would block someone
who has no way to clear it. What earns a line in the first place is in
[CONTRIBUTING.md](CONTRIBUTING.md#what-goes-on-the-roadmap).

## Roadmap

See [ROADMAP.md](ROADMAP.md) for where Nescio is headed. Near-term work is the
learning loop: making it trustworthy end to end, turning the trail into a real
readiness signal, then lifting learnings across repos. **Earned per-repo autonomy
is parked** — deliberately held until the loop has run long enough to produce
evidence worth arguing with, not abandoned. An OpenAI Codex adapter and the
installer's config-reconciliation arc are on the roadmap but unscheduled.

It's directional, not dated; the [open issues](https://github.com/noctua84/nescio-ai/issues)
and [milestones](https://github.com/noctua84/nescio-ai/milestones) are the source
of truth.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
