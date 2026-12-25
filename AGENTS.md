# AGENTS.md

Brief for any agent — Claude Code or otherwise — working *on* this repository.
This is a contributor brief, not the crew's user-facing brief: it is not loaded
by Claude Code and `CLAUDE.md` does not import it.

## What this repo is

NescioAI is a portable, version-controlled agent crew **for Claude Code**:
`agents/*.md` charters, `skills/*/SKILL.md`, `hooks/` (the learning loop and three
PreToolUse guards: `check_file_guard.py` for `qa-guard`, `planner_spawn_guard.py`
for `planner`, and `pr_qa_gate.py`, a global gate on PR creation), and `memory/`. **Claude Code is the reference harness** and the only one with
first-class support. If you are an agent running under a different harness
(Codex CLI, OpenCode, etc.), you can still work on this *repository's own
source* — read, edit Python and Markdown, run the test suite — but you are not
expected to execute the crew's `agents/` charters as subagents; those assume
Claude Code's dispatch model.

## How to work here

- Challenge assumptions; if something looks wrong, say so and explain why.
- Look up the actual API or doc before acting — don't guess.
- Say "I don't know" rather than fabricate. A wrong confident guess is worse
  than an honest gap.
- Follow the existing patterns in the codebase over inventing new ones.
- Fix root causes, not symptoms. Test-cover what you change.

## Invariants that bite

- **Python 3.13, stdlib only** (see `memory/repo/nescio/adr/0001-no-agent-frameworks-in-nescio.md`).
  Don't add a dependency to reach for a library a stdlib module already covers.
- Package/run with `uv`.
- Tests are `unittest`, run with:
  `PYTHONPATH=scripts python -m unittest discover -s tests -v`
  There are three more roots this command does not reach: `docs_site/`, `brand/`
  and `harnesses/` (`python -m unittest discover -s <root> -v`; `harnesses/`
  holds the Codex generator parity tests). See `CONTRIBUTING.md`.
- Conventional commit messages (`feat` / `fix` / `chore` / `docs` / `refactor`).
- Branch for changes; never commit straight to the default branch.
- ADRs live in `memory/repo/nescio/adr/`, indexed by `scripts/wiki_index.py`.
- The three builder charters are generated: edit `agents/_src/tiers.md.tmpl` and
  run `python scripts/render_tiers.py`. A hand edit reds the required `tests` job;
  the project hook that blocks it inside Claude Code (`scripts/tier_hook.py`) does
  not run under other harnesses.
- Module tripwire: files over 600 lines are checked by `scripts/module_scan.py`;
  see `CONTRIBUTING.md`'s "module gate" section for what clears it.

## Two hard boundaries

1. **Nothing non-Claude goes in `agents/`.** Every `agents/*.md` is a Claude Code
   agent charter with a Claude model ID in its frontmatter;
   `tests/test_agent_definitions.py` pins the allowed model IDs and reds on
   anything else. A non-Claude rendering of a charter is a *generated*
   artefact, not a hand-edit to `agents/`.
2. **Generated harness artefacts live under `harnesses/`, never in `agents/`.**
   `agents/` stays the single source of truth, Claude-shaped. Support for
   another harness is a generator that reads `agents/*.md` and emits into
   `harnesses/<target>/` — never a hand-maintained fork.

## Where to go next

- `CONTRIBUTING.md` — ground rules, how to add an agent or skill, the test
  commands, the module gate, commit/PR conventions. Read it before making a
  change; this file does not repeat it.
- `CLAUDE.md` — what Claude Code itself loads when working on this repo (a
  user-customisable template that `install.py` also composes into installers'
  global briefs).
- The "Using Nescio outside Claude Code" section in `README.md` and the
  `outside-claude-code.md` docs-site page (companion work; see the portability
  docs for what transfers to other harnesses, what needs translation, and what
  stays Claude-only) cover using the crew's *output* elsewhere. This file
  covers contributing to the crew's *source*.
