# Contributing to Nescio

Thanks for your interest. Nescio is a configuration framework for Claude Code —
mostly Markdown (agents, skills, memory) plus small Python glue.

## Working on this repo from another harness

If you are an agent working on this repository's own source under a harness
other than Claude Code (Codex CLI, OpenCode, etc.), read `AGENTS.md` first
(upstream checkout only; derived instances do not receive it) —
it is a standalone contributor brief for exactly that case and is not loaded
by Claude Code. It points back here for the ground rules below rather than
repeating them.

## Ground rules

- **Portable and self-contained.** No hard dependency on a specific plugin,
  employer, or machine. The crew must work on a fresh clone with no plugins.
- **Never commit private or machine-specific data.** Copy
  `scrub-terms.local.example` → `scrub-terms.local` (gitignored), add your own
  identifiers, and run `python scripts/scrub_check.py` before pushing. CI runs the
  secret/path baseline on every push.
- **Match the existing style.** Functional agent names, concise charters,
  on-demand memory and skills, no prompt-stuffing.

## Adding an agent

An agent is registered in three places. The first two are load-bearing — the
required `tests` job fails if you skip either. The third is the docs catalog,
and it is **a courtesy, not a gate**.

1. **Create `agents/<name>.md`** with frontmatter (`name`, `description`,
   `model`, and `tools`) and a prose charter. Declare an explicit `tools:`
   allowlist — it is closed by default, whereas a `disallowedTools` denylist
   inherits every tool the host injects, including MCP servers, so a new one
   showing up later is granted silently instead of reviewed. Add
   `omitClaudeMd: true` when the agent's work does not depend on the project's
   own rules (e.g. it only reads external docs or searches the codebase). Keep
   the name functional and the mission single-purpose. Set `autoCompactWindow` only when an agent should compact earlier, as a plain integer token count from 100000 to 1000000 (`400000`, not `400k`; Claude Code 2.1.296 or later), kept identical across the builder tiers that `TestBuilderTierParity` compares.
2. **Register it in `scripts/_crew_common.py`.** Add it to `PAIRS` if the
   philosopher theme should rename it, or to `THEME_INVARIANT_ROSTER` if the
   name stays put. Then add it to whichever write-policy set applies:
   `CODE_WRITERS` for an agent that edits production code, `BOUNDED_WRITERS` for
   one whose charter limits it to tests or docs, `WRITE_BOUNDED` for one barred
   from `Edit` but holding `Write` for a single named purpose.
3. **Optionally route it in `AGENT_GROUPS` in `docs_site/catalog_groups.py`.** That
   table is a routing table, not a roster — pick the lifecycle bucket the agent
   belongs in. **Skip it and nothing breaks.** The generator is lenient: an
   unrouted agent still renders on the docs site, under an "Other" heading, with
   a warning on the generator's stderr. A maintainer can bucket it later. Choose
   a bucket if you have an opinion about where it reads best; that is the only
   reason to.
4. **Optionally regenerate the catalog and commit its output:**

   ```
   python docs_site/gen_catalog.py
   ```

   `docs_site/docs/agents.md` is a generated artefact — do not hand-edit it. But
   a stale copy blocks nothing: no required CI job checks it for drift, and the
   published site does not read it. `.github/workflows/docs.yml` regenerates the
   pages before `mkdocs build`, so the deployed site is correct whether or not
   you ran this. Running it just keeps the committed copy honest.

   For maintainers reading this: the strict guarantee still exists, it just is
   not in anyone's way. `docs_site/test_gen_catalog.py` asserts that
   `AGENT_GROUPS` matches `agents/*.md` exactly, in both directions, and that
   the committed pages are current. Both assertions run in the **`docs-tests`**
   job, which is advisory and deliberately not a required check — so drift is
   visible to the people who can fix it without standing between a contribution
   and the merge button.
5. **Run the suites.** There are four unittest roots; `discover -s tests` does
   **not** reach the other three:

   ```
   PYTHONPATH=scripts python -m unittest discover -s tests
   python -m unittest discover -s docs_site
   python -m unittest discover -s brand
   python -m unittest discover -s harnesses
   ```

   `tests/` is the required CI job. `harnesses/` (the Codex generator parity
   tests) runs in the non-required `docs-tests` job.

   The `docs_site` suite and `mkdocs build` require the **functional** roster on
   disk — the catalog is pinned to functional names by design — so if you have
   run `python scripts/apply_theme.py philosophers` in this checkout, run
   `python scripts/apply_theme.py functional` first. `discover -s tests` stays
   green either way, which makes the failure look unrelated.

The crew diagram (`brand/make_diagrams.py`, inlined on the docs homepage) is
**not** regenerated from `agents/`. It draws a fixed subset and is a known
manual follow-up, tracked separately — adding an agent does not update it.

### Choosing an agent's model

The allowlist is `ALLOWED_MODELS` in `tests/test_agent_definitions.py`. Anything
not in it fails `test_model_is_allowed` on the required `tests` job.

**In the CLI, an agent's frontmatter `model` overrides `settings.json`'s
`model` wholesale.** Not merged, not defaulted — replaced. Measured on Claude
Code CLI 2.1.274: an agent declaring `model: claude-haiku-4-5`, run against a
`settings.json` declaring `"model": "opus[1m]"`, reported only Haiku keys in the
`modelUsage` block of `claude -p --output-format json`. Every agent in this repo
declares its own `model`, so in that surface a settings-level `model` controls
none of them.

The consequence is a silent failure worth naming explicitly, because it looks
like configuration and behaves like nothing: setting `"model": "opus[1m]"` in
`settings.json` and assuming a CLI session gets a 1M window. It does not. The
window stays at the default, long sessions hit the limit and fail rather than
extend, and no error points at the mismatch.

**The Claude Desktop app does not behave this way.** Reported by an operator and
not re-verified here: Desktop takes the context window from the app's own
settings regardless of what an agent's frontmatter declares, so an app configured
for 1M gets 1M whatever the charter says. Configure the two surfaces separately.
The practical consequence is that a frontmatter suffix is a **CLI** fix — if long
sessions hit the limit in Desktop, the app setting is what needs changing, and
editing charters will appear to do nothing at all.

Establish which surface you actually care about before changing either one. The
measurement above covers the CLI only; Desktop's precedence has not been probed
in this repo, so that half of the claim rests on operator experience rather than
a reproducible check.

**In the CLI, the context window is part of the model identifier.** Claude Code
accepts a `[1m]` suffix — `model: claude-opus-5[1m]` — to request the 1M-context
variant. It is not a separate setting, so it travels with the frontmatter and is
overridden along with it. Verified the same way and on the same version: an agent
declaring `claude-sonnet-5[1m]` reports `"contextWindow": 1000000` under a
`claude-sonnet-5[1m]` `modelUsage` key whose `canonicalModel` is
`claude-sonnet-5`.

`ALLOWED_MODELS` accepts a suffixed name via `CONTEXT_WINDOW_SUFFIX`; the strip
removes exactly one occurrence, so `[1m][1m]`, `[1M]` and `[2m]` all still fail
rather than quietly downgrading the agent to the default window.

No agent here carries the suffix by default. The coordinator is the one that can
exceed 200K — it accumulates every subagent report in a single context, while
subagents each get a fresh, small one — but whether a given deployment needs
that is an instance decision, and the 1M variant is priced differently. If you
add it to an agent in this repo, say why in the PR; if you are an instance
overlaying this one, expect `sync_from_upstream.py` to revert it, since `agents/`
is a framework path, and expect it to have no effect at all in Desktop.

**Agent effort levels govern dispatched agents, not the session.** Measured with
Claude Code CLI 2.1.312 (two runs per arm, so directional): `claude-haiku-5-5`
resolves and reports `contextWindow: 1000000` with no `[1m]` suffix — if the 5.5
generation carries 1M natively, the `[1m]` suffix apparatus above is moot for
this crew and the preceding 200K-cap paragraph applies only to the superseded,
non-`5-5` pins; re-verify per model before relying on either. A frontmatter
`effort:` is honoured when the agent is dispatched as a subagent — the same prompt
on a haiku-5-5 subagent produced ≈11–15k output tokens at `low` vs ≈18–24k at
`high`. When the agent runs as the main session (`claude -p --agent`), frontmatter
`effort` showed no effect while `--effort low/high` moved output 283 → 507 tokens,
so the session effort (settings `effortLevel`, `--effort`) governs the orchestrator.

## Adding a skill

Create `skills/<name>/SKILL.md` with `name` / `description` frontmatter and the
capability's instructions. It's discovered by name and loaded on demand.

Then add the name to a group in `SKILL_GROUPS` in `docs_site/catalog_groups.py`. A
skill missing from every group still builds, but lands under "Other" with a
warning. Regenerate the catalog with `python docs_site/gen_catalog.py` and commit
the pages it rewrites (`docs_site/docs/skills.md`, and any others that change).
The docs build refuses a stale page, so skip the regeneration and it fails.

## Changing behavior

Agents are prompts, so verify a change by **exercising it**, not just reading it —
the `agent-evaluation`, `prompt-testing-plan`, and `prompt-evaluation-harness`
skills help. See `docs/specs/` for worked example design specs (the brainstorm →
spec format).

### Editing the builder tiers

`agents/builder.md`, `builder-standard.md` and `builder-simple.md` are generated.
Edit `agents/_src/tiers.md.tmpl`, then run `python scripts/render_tiers.py`;
`tests/test_render_tiers.py` fails on a hand edit to a charter. Text outside a
`<!-- tier: ... -->` block reaches all three tiers. Tier blocks may appear only
above `## Your Purpose`, because everything below it is the shared contract. See
`docs/design/builder-tiers.md` for what may differ between tiers and why.

Inside Claude Code, the project hook `scripts/tier_hook.py` (registered in
`.claude/settings.json`) regenerates the charters after every template edit and
refuses a direct edit to a charter. It needs `python` on PATH, and Claude Code
asks you to trust the project's hooks the first time. Edits made outside Claude
Code still need `python scripts/render_tiers.py`; CI catches a stale charter.

## Running the tests

```
PYTHONPATH=scripts python -m unittest discover -s tests
```

That is the canonical command, and what CI runs. Python 3.13 is the floor
(`requires-python = ">=3.13"`).

If a local `pytest` wrapper reports `Path.read_text() got an unexpected keyword
argument 'newline'`, it is invoking an out-of-contract interpreter — `newline=`
is valid on `read_text` from 3.13 onward. That is a stale interpreter, not a real
failure, and it is **not** a reason to delete the `newline=""` arguments in
`scripts/apply_theme.py`: they are the fix that stops a rewritten charter coming
back as CRLF against a `.gitattributes` that pins `eol=lf`.

## What goes on the roadmap

`ROADMAP.md` lists **planned features** — capabilities the project intends to
have. It is not a mirror of the issue tracker. An issue gets a line when a
**maintainer** applies the `roadmap` label, which happens at triage, not at
filing. Contributors cannot apply it themselves, and nothing written in an issue
grants or forfeits it.

**Gets a line:** a new capability, skill, agent, or subsystem; a deliberate
change to how an existing capability is designed; an evaluative spike whose
outcome is a capability decision. Work in the *Parked* milestone still gets a
line — `deferred` means held, not abandoned, and the two labels coexist.
*Example: #29, an OpenAI Codex CLI adapter — a capability the project does not
have yet.*

**Does not get a line:** bugs and crashes; CI, release, and packaging plumbing;
documentation debt; housekeeping and audits. These are tracked as issues and
shipped normally — the roadmap is about direction, not about the backlog.
*Example: #71, a cp1252 crash in `promote_learnings.py` — a defect in something
that already ships.*

**To be roadmap-ready an issue needs:** a title that reads as a capability (not a
symptom); the problem or use case in one paragraph; the proposed shape; and what
you considered instead. If a maintainer cannot write a one-line roadmap bullet
from your issue, it is not ready for one.

When you open or close an issue that carries the `roadmap` label, update
`ROADMAP.md` in the same breath — the `roadmap` CI job will tell you if you
forgot.

## Commits & PRs

- Conventional commits: `feat` / `fix` / `chore` / `docs` / `refactor`.
- Keep PRs focused; describe the scope and how to verify.
- Branch for changes; don't commit straight to the default branch.

### The module gate

`.github/workflows/module-gate.yml` runs `scripts/module_gate.py` on every PR.
It asks for a verdict when a file your PR **adds lines to** is over the
module-size tripwire (600 lines by default; 800 for test files; see
`## Architecture` above for how a project overrides either) **and** one of
these holds:

- the file is **new** and born over the tripwire;
- the file **crossed** the tripwire in this PR (at or under it at the merge
  base, over it now); or
- the file was already over it and **grew substantially**: net growth of at
  least `min(150 lines, 25% of its merge-base size)`. Override with
  `Module growth: <N> lines.` and/or `Module growth: <P>%.` in `## Architecture`.

A small edit to a file that was already over the tripwire is *listed* in the
gate output ("over tripwire, small change: no verdict needed") but passes. A
file you only shrink never trips it, and neither does one that stays under the
tripwire. Growth is measured net (head minus merge base), so a rewrite that
churns lines without growing the file does not count.

**Splitting is never required.** The obligation is to look and say what you
found — the `modular-design` skill's three tests (reasons to change, shared
state, call-graph shape) tell you what to look for. Clear the gate with one
line in a commit message or the PR description:

```
Module-check: path/to/file.py — cohesive, one reason to change
```

`—`, `-`, and `:` are all accepted as the separator, case-insensitively. The
free text just has to say something real — "looked, it's fine" is a verdict;
an empty acknowledgement is not one.

## License

By contributing, you agree that your contributions are licensed under the
project's [MIT License](LICENSE).
