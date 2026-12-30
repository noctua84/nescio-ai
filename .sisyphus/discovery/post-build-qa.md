# Discovery Brief: post-build QA — mandatory QA gate before PR + UI/design QA agent

Two independently shippable units:
- **A. Mandatory QA before PR** — PreToolUse hook denying `gh pr create` without a QA
  verdict for HEAD (explicit override allowed); reviewer (pyrrho) gains plan-conformance
  and performance passes plus a machine-readable verdict; orchestrator VERIFY non-skippable.
- **B. UI QA agent `zeuxis`** — read-only; playtests a running UI via Playwright scripts run
  through Bash and compares against design targets (Figma when linked, else images).
  Dispatched in VERIFY behind a "touches UI" gate.

User decisions (2026-12-23): hook + explicit override; Playwright via Bash (no MCP);
design source mixed (Figma values when a link is given, image comparison otherwise).

## Codebase map
- `agents/reviewer.md` — pyrrho charter. Passes 1–6 at L33–94 (scope, static, security,
  regression, maintainability, bugs). No plan-conformance or performance pass; "Performance"
  exists only as a finding category (L118). Report: `docs/reports/YYYY-MM-DD-<topic>.md`,
  header has Date/Auditor/Scope/Severity Summary — **no commit SHA, no PASS/FAIL field**.
  In WRITE_BOUNDED, SHELL_BOUNDED and Codex `[emit]` → regenerate `harnesses/codex/agents/reviewer.toml`.
- `agents/orchestrator.md` — VERIFY L618–730 (qa-guard L622, CI Gate Audit L650, reviewer
  dispatch L692–709 mentions "plan alignment" only in the prompt, L703). Skip rule L935
  "If the user wants to skip a phase → allow it". Librarian gate L82–93 = template for a UI gate.
  DELIVER "Commit + PR" L790.
- `scripts/_crew_common.py` — the single name/roster table: PAIRS L33–43 (functional→classical,
  e.g. reviewer→pyrrho L36), PAIR_RATIONALE L59–75 (pinned equal to PAIRS by
  `docs_site/test_gen_theme.py`), CODE_WRITERS L124, BOUNDED_WRITERS L134, WRITE_BOUNDED L146,
  BOUNDARY_SCOPE_TERMS L246–252, SHELL_BOUNDED L325–335, SHELL_BOUNDARY_TERMS L345.
- `hooks/check_file_guard.py`, `hooks/planner_spawn_guard.py` — guard pattern: `evaluate(event)`
  returns deny reason or None; `main()` prints `hookSpecificOutput` deny JSON, exit 0; any
  exception → exit 2 (fail closed). `hooks/shell_write_targets.py` = shared shell splitting.
- `install.py` — `wire_check_file_guard_hook` L807–832, `wire_planner_spawn_guard_hook`
  L835–855, `_wire_command_hook` L528, call sites L1009–1010 & L1071–1072;
  extras `{"onFailure": "block", "timeout": 10}`. Hooks installed globally into ~/.claude/settings.json.
- `harnesses/codex/mapping.toml` — every charter must be in `[emit]` or `[exclude]`;
  CI runs `gen_codex_agents.py --check` (tests.yml L416).
- `tests/test_agent_definitions.py` — TestRoster L447, TestEditPermissions L632 (pins
  writer count == 6, L689), TestToolAllowlists L1297, TestOmitClaudeMd L1441,
  TestOrchestratorWiring L2504 (may pin VERIFY text), TestShellBoundary L3023.
  Hook tests: `tests/test_check_file_guard.py`, `tests/test_planner_spawn_guard.py`.
- Docs: README agent table L106–114, theme table L165–171, boundary prose L124–128,
  Codex list L202–203; docs_site catalog generated from frontmatter.
- Other PR openers: `commands/harvest-memory.md:344` (memory-only PRs),
  `github-action/scripts/claude-review/open-learning-prs.sh:144` (CI shell, not a Claude hook path).

## Conventions to match
- Charter frontmatter: name, description (≥40 chars, "Distinct from …" sentence), model,
  effort, explicit `tools:` allowlist. Read-only agents with Bash need the literal
  `Hard shell boundary:` paragraph (terms: never, delet, mktemp -d, exact path) — copy reviewer.md L21–29.
  Report-writing agents need `Hard file boundary:` + BOUNDARY_SCOPE_TERMS entry.
- New agent = functional on-disk name + classical alias in PAIRS (proposal: `ui-reviewer` → `zeuxis`).
- Tests: `unittest` (not pytest), `PYTHONPATH=scripts python -m unittest discover -s tests -v`;
  hook tests use JSON event fixtures + builder helpers. Ruff `E9,F`.
- Conventional commits; never a bare `#N` or `Refs #N`. Module tripwire 400 lines.

## Constraints and hazards
- `.sisyphus/` and `docs/reports/` are **tracked**: a verdict committed there moves HEAD past
  the reviewed SHA. Store the machine verdict untracked, per worktree, e.g.
  `$(git rev-parse --git-dir)/nescio-qa/<sha>.json`; hook allows when HEAD == verdict SHA, or
  when `verdict_sha..HEAD` touches only report paths (docs/reports/, .sisyphus/).
- Hook is global → it would fire in **every repo** the user has, including non-crew ones.
  Needs a scoping rule (opt-in per repo, or exemptions) — open question.
- Hook crash must not brick all Bash: evaluate must return None fast for any command that
  is not `gh pr create`; only then can it fail closed. Keep `onFailure: block` scoped by that.
- Bypassable by `gh api`, web UI, GitHub MCP tools, aliases — it's a guardrail against
  accidental skip, not a security control. Say so in docs.
- Override cannot be told apart from the model writing it. Make it explicit, reasoned and
  logged (e.g. `NESCIO_QA_OVERRIDE="<reason>"` env prefix in the command), surfaced in the PR body.
- harvest-memory PRs (memory-only diff) must not be blocked → path-based exemption.
- Hook input carries `agent_type` only inside subagents; the main session is anonymous —
  the PR hook must not key on agent identity.
- Writer-count test pins 6 writers; zeuxis (report-only Write) belongs in WRITE_BOUNDED, not
  CODE_WRITERS — verify the count test's set.
- zeuxis must start and stop only its own dev-server process; must never get Figma write
  tools (use_figma, generate_figma_design, upload_assets…).

## External research
- Playwright library mode: `import { chromium } from 'playwright'`; `npx playwright install chromium`.
  Headless default. `page.accessibility` removed in v1.57 → `locator/page.ariaSnapshot()`
  (`boxes` option v1.60 gives element geometry). Diagnostics: `console`, `pageerror`,
  `requestfailed` + `response.status()>=400`. Screenshot: `animations:'disabled'`, `mask`, `style`,
  `scale:'css'|'device'`; fixed `viewport` + `deviceScaleFactor`; await `document.fonts.ready`.
  Agent must check installed version before using newer APIs.
- `toHaveScreenshot` belongs to @playwright/test → standalone diff with pixelmatch + pngjs
  (same-size inputs required; threshold 0.1; AA ignored). Don't stretch mismatched sizes — crop/pad
  and report size mismatch. Diff ratio is a triage signal, not a verdict.
- Figma MCP: get_design_context (values+code for a node), get_variable_defs (tokens),
  get_screenshot (image to model; file output unverified), get_metadata (geometry). Needs
  node-id link. Read limits: View/Collab 20/month, Dev 200/day, Full 5k–10k/day → must fall back to images.
- Hooks: deny via `hookSpecificOutput.permissionDecision:"deny"`; non-0/2 exit fails open unless
  `onFailure:"block"`; hooks fire for subagent Bash calls.
- Research (FullFront, DiffSpot, CANVAS): VLMs weak at fine-grained alignment/spacing/CSS
  property differences; structured design metadata beats image-only. → LLM for coarse judgment,
  measurement (computed style vs tokens, boxes, pixel diff) for spacing/colour/type.

## Assessment
A: extend reviewer with passes 7 (plan conformance — every plan task/acceptance criterion
checked, unplanned changes flagged) and 8 (performance — N+1, unbounded loops/queries, hot-path
allocation, bundle/render cost for UI), add `**Commit:**` + `**Verdict:** PASS|PASS_WITH_FINDINGS|FAIL`
to the report header and write the untracked verdict JSON. New hook `hooks/pr_qa_gate.py`
mirrors planner_spawn_guard structure. Orchestrator: VERIFY may not be skipped; skip rule narrowed.
B: `agents/ui-reviewer.md` (zeuxis), two modes (playtest, design-fidelity), measured-first,
model-judgment-second, approximate-verdict labelling without Figma; writes report + screenshots;
verdict JSON compatible with A so the hook can require it for UI-touching diffs (later, optional).
Rejected: a single combined "QA" agent (dilutes reviewer); Playwright MCP (user choice);
LLM-only visual comparison (unreliable per research).

## Open questions
1. Hook scope — opt-in per repo (marker file/CLAUDE.md line) or on everywhere with exemptions? (user)
2. Does a FAIL verdict block the PR, or only a missing verdict? (user)
3. Should the hook also require a zeuxis verdict when the diff touches UI? (user; default: not in v1)
4. Where zeuxis screenshots live — untracked git-dir store vs committed under docs/reports/. (default: untracked)

## Decisions (resolved 2026-12-23)
1. Hook scope: **on everywhere** (crew is machine-global), with automatic exemptions
   (docs-only / memory-only diffs, report-only diffs) + explicit logged override.
2. FAIL verdict **blocks** the PR (needs PASS or PASS_WITH_FINDINGS, or override with reason
   that is surfaced in the PR body).
3. zeuxis verdict **not** required by the hook in v1 — orchestrator VERIFY only; follow-up later.
4. zeuxis screenshots/diffs stored **untracked** per worktree (git-dir store); report links them.

## Analysis outcomes (scout + aristotle, 2026-12-23) — supersedes earlier Assessment where they conflict
- **Flow fix (prerequisite):** reviewed state != pushed state today (qa-guard fixes uncommitted
  orchestrator.md L652; doc-writer commits after VERIFY L756–776; DELIVER commits L797–800).
  → Commit qa-guard fixes at end of VERIFY Step 1; move Documentation Update before reviewer.
- **Binding:** verdict keyed on tree hash, not SHA: `{sha, tree, verdict, report_path, counts, ts}`
  under `git rev-parse --path-format=absolute --git-common-dir`/nescio-qa/. Allow when the
  checked ref's tree == verdict tree, or diff touches only exempt dirs. Patch-id/rebase tolerance: cut from v1.
- **Writer:** `scripts/record_qa_verdict.py` (called by pyrrho via Bash) derives verdict from counts;
  shared module for record format + path resolution, imported by hook and script. Integrity:
  hook checks report_path exists and its `**Commit:**/**Tree:**/**Verdict:**` header matches.
- **Verdict:** FAIL = any Critical/Major tagged [VERIFIED]/[INFERRED]; [UNVERIFIED]-only →
  PASS_WITH_FINDINGS (consistent with reviewer.md L175). Scoped re-review mode for fixes.
- **Detection:** cheap non-raising prefilter first; then `_split_segments` token match (env
  assignments, wrappers, gh/gh.exe, `cd`/Set-Location/pushd adjust cwd). Tools: Bash + PowerShell,
  plus `gh api … pulls` POST and GitHub MCP `create_pull_request`. `--head <branch>` → check that
  ref's tree; `--base` → merge-base for exemptions; no git repo → allow with stderr note.
- **Exempt dirs only:** docs/, .sisyphus/, memory/ — never by `.md` extension. Unresolvable base → no exemption.
- **Override:** a `QA-Override: <reason>` (≥15 chars) line in the PR body (`--body` or read
  `--body-file`/`-F`); logged to `<common-dir>/nescio-qa/overrides.log` (log failures non-fatal).
  Deny message: do not route around; run reviewer, or override with a visible reason.
- **Reviewer:** passes 7 (plan conformance; N/A when no plan — never FAIL alone) and 8
  (performance, evidence-based, no benchmarking). Charter + tests carve-out for the helper script.
  No verdict for dirty trees or non-HEAD ranges.
- **zeuxis (`ui-reviewer`):** opus/medium. **No Figma MCP tools in v1** — orchestrator fetches
  get_design_context/get_variable_defs once into `.sisyphus/design/<name>.md`; pasted images are
  saved to files with viewport width + DPR. Required inputs from orchestrator (else BLOCKED):
  dev-server command, port, auth (test account or storageState outside repo — never real
  customer creds), seed data, viewports (design widths + one mobile), theme, locale.
  Free dedicated port; confirm served build is this worktree; kill process tree (`taskkill /T`).
  Never `npm install` in the product repo — missing deps → BLOCKED. Playwright/pixelmatch
  installed in its mktemp dir (or the product's own). Shell boundary carve-outs: Playwright
  browser cache, its dev server's build caches, screenshot store in common dir.
  Runs **before** pyrrho in VERIFY (Step 2a), gated like librarian (~15 lines in orchestrator).
- **Scope-outs (document):** web UI, CI-opened PRs (release-please, github-action), patch-id
  tolerance, shipped capture helper, zeuxis verdict in hook.

## Scope decisions (2026-12-23, round 2)
- Post-PR pushes: **not gated in v1** — document the gap.
- Draft PRs: **gated** like normal PRs (override line for deliberate early-feedback drafts).

## Decisions (round 3, 2026-12-23)
- D11 confirmed: UNVERIFIED-only Critical/Major → PASS_WITH_FINDINGS + loud warning + `unverified_blockers` count.
- D1 confirmed: functional name `ui-auditor`, classical `zeuxis`.
- D13 (coordinator): override nudge plugs into existing harvest_nudge SessionStart hook.

## PR B refresh (2026-12-28, branch `feat/ui-auditor-agent` from origin/main 58a0916, after 1.13.0)
PR A (gate, pass 7/8, recorder) and the review turn-budget fix are merged. The PR B
tasks B2–B6 in `.sisyphus/plans/post-build-qa.md` still hold. The drift is:
- **Tripwire is now 600** (CLAUDE.md, PR 301). `scripts/_crew_common.py` is 399
  lines, and about 8 roster lines keep it under 600, so **no `Module-check:` line is needed**.
  `agents/orchestrator.md` is 995 lines (a charter, accepted); Step 2a adds under 30.
- **VERIFY shape after PR A:** Step 0 docs (L622), Step 1 CI gate + audit + "Commit
  the fixes" (L650–724), Step 2 QA audit "Mandatory before any PR" (L726). Step 2a
  goes between L724 and L726. Fixes from Step 2a are builder tasks, committed before
  Step 2, so the reviewer still audits the shipped tree.
- **zeuxis report path** `docs/reports/…-ui-<topic>.md` is a `.md` under `docs/`,
  which is exempt under D12. Committing it after the reviewer's verdict does not
  invalidate the gate. zeuxis writes a Commit/Tree/Verdict header but never runs the recorder
  (the hook only reads the reviewer's record).
- **Themed-instance sync (one pass behind, no lockout).** `sync_from_upstream` renders
  with dest's *old* PAIRS. The first sync therefore delivers `ui-auditor.md` under its
  functional name. That is self-consistent: `name: ui-auditor` contains no roster
  word, so the residue check does not fire. `zeuxis.md` appears on the next sync pass or
  `apply_theme.py philosophers` run. This is why D1 picked `ui-auditor`. Put it in the PR body.
- **Pins to edit:** `tests/test_agent_definitions.py:729` (WRITE_BOUNDED literal),
  `tests/test_apply_theme.py:427` ThemeNamePinTest PAIRS literal,
  `_crew_common.renamed_agents` docstring ("eleven … nine PAIRS" → twelve/ten),
  `docs_site/catalog_groups.py:87` Verify bucket, `brand/make_diagrams.py:261`
  CREW_GROUPS (+ regenerate the SVG). The Codex `[exclude]` table is in `harnesses/codex/mapping.toml`.
  `docs_site/test_gen_theme.py` pins PAIR_RATIONALE == PAIRS.
- **Installed crew is pre-PR-A.** `~/.claude/agents` points at the brain checkout,
  which is not synced yet: no `pr_qa_gate` hook, no `record_qa_verdict.py`, and the
  installed pyrrho is the old charter. In VERIFY, pass the new reviewer instructions
  inline and run `python <worktree>/scripts/record_qa_verdict.py`, as PR A did.
  The `ui-auditor` subagent type does not exist in this session either, so the live smoke
  runs it as `general-purpose` with the charter text inline.
- **Smoke prerequisites present:** Node 26.5, npm 11.11, and the Playwright browser cache
  (`%LOCALAPPDATA%/ms-playwright`, chromium builds 1234/1254).
- **Capture/diff helper:** none. A shipped helper is a scope-out (the agent writes
  its Playwright/pixelmatch script into its own `mktemp -d`), so there are no helper tests.
