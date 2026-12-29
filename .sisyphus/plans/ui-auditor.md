# PR B: UI auditor `ui-auditor` (`zeuxis` in the philosophers theme)

## TL;DR
> A new read-only agent `agents/ui-auditor.md`. It playtests a running UI with
> Playwright in library mode, run through Bash (no Playwright MCP), and measures the
> UI against design values. The design source is Figma values captured by the
> orchestrator, or reference images; image-only findings are labelled `approximate`.
> It writes only its report and its screenshots. Screenshots go to an untracked
> git-dir store. It starts and stops only its own dev server, and it returns a
> verdict with severity-ranked findings.
>
> The orchestrator dispatches it in a new VERIFY Step 2a, behind a "touches UI" gate,
> before the reviewer. The pre-PR hook does **not** require its verdict in v1.
>
> This plan refreshes B2–B6 of `.sisyphus/plans/post-build-qa.md` for main after
> 1.13.0. Those tasks and their socrates/validator round-2 fixes are carried over;
> the drift is listed in the brief's "PR B refresh" section.

## Revision log (round 1: validator OKAY; socrates material objections, all applied)
- **R1 Windows lifecycle.**
  - Git Bash rewrites `/T` to `T:/`. `$!` is an MSYS PID, not a Windows PID.
  - Start through `powershell.exe -NoProfile -Command "(Start-Process … -PassThru -WindowStyle Hidden).Id"`.
  - Kill with `MSYS_NO_PATHCONV=1 taskkill /T /F /PID <pid>`, then check the port is free with `netstat -ano`.
  - The PID file is written to the store before the first flow runs.
  - Step 2a recovers a dead run by that PID.
  - B5 pins the working form.
- **R2 Step 2a loop.**
  - Only `[VERIFIED]`/`[INFERRED]` Critical/Major findings become builder tasks.
    `approximate`, `[UNVERIFIED]` and intent-conflicting deviations go to the user at
    Step 3.
  - At most 2 fix rounds.
  - Fixes re-run Step 1 (`qa-guard` + audit + commit) before Step 2.
  - Step 2a gets its own `### Step 2a: UI Audit` heading. Without it,
    `tests/test_post_build_qa_charters.py:159-166` goes red.
- **R3 Captured-data privacy.**
  - Strip query strings and fragments from URLs.
  - Redact bearer, JWT and key-like tokens before anything reaches the report.
  - A ready-running URL is accepted as-is only on localhost. Otherwise the
    orchestrator must state that the environment is a sandbox, else `BLOCKED`.
- **R4 Prune dropped.** It contradicted the "never delete what you did not create"
  boundary. Retention is now a scope-out (a follow-up for the repo-hygiene
  scripts). Carve-outs are **write-only**, and the npm cache is added to them.
- **R5 Smoke strengthened.**
  - A child-spawning server command is handed to the agent.
  - A `.sisyphus/design/smoke.md` Figma-style value runs alongside the PNG.
  - A negative control: one matching element must not be flagged.
  - The file criterion is restated.
- **Validator additions to B3.**
  - `docs_site/test_gen_theme.py:85` `test_pair_count_is_nine` becomes ten.
  - `docs_site/docs/index.md:138` "sixteen specialists" becomes seventeen.
  - Regenerate `docs_site/docs/agents.md` (`python docs_site/gen_catalog.py`).
  - Add `zeuxis` to `docs_site/test_gen_catalog.py` `THEMED_AGENTS` and bump its
    count (L545) to 12.
  - Fix the stale "eleven/nine" comments: `scripts/apply_theme.py:8,374`,
    `scripts/sync_from_upstream.py:29` and `tests/test_sync_theme_mirroring.py:60`.
- **Validator trap for B4.** `docs_site/test_gen_lifecycle.py` pins section
  digests (`gen_lifecycle.SECTION_ANCHORS`). If B4 changes a pinned section, re-read
  that prose and update its digest. Any `gen_lifecycle.py` edit needs
  `docs_site/docs/lifecycle.md` regenerated.

## Context
- **Brief:** `.sisyphus/discovery/post-build-qa.md`. Its "Decisions", "Analysis
  outcomes", "Scope decisions", round-3 decisions and the "PR B refresh" section
  are binding.
- **Branch:** `feat/ui-auditor-agent`, from origin/main 58a0916.
- **CI checks** (all must be green):
  - `PYTHONPATH=scripts python -m unittest discover -s tests -v`
  - `uvx ruff@0.16.10 check .`
  - `python -m unittest discover -s docs_site -p "test_gen_*.py" -v`
  - `python -m unittest discover -s docs_site -p "test_site_*.py" -v`
  - `python -m unittest discover -s harnesses -v`
  - `python scripts/gen_codex_agents.py --check`
- **Commits:**
  - Use the prefixes `[impl]`, `[test]`, `[docs]` and `[chore]` inside conventional
    commit messages.
  - Never write a bare `#N` or `Refs #N`.
  - Never name a private repository.
- **Tripwire:** 600 lines (CLAUDE.md).
  - `_crew_common.py` is 399 lines and stays under it, so no `Module-check:` line
    is needed.
  - `orchestrator.md` (995 lines) is accepted as a single-prompt charter; growth
    stays under 30 lines.
  - `tests/test_agent_definitions.py` and `tests/test_apply_theme.py`: edit only
    the pinned literals there. New tests go in new files.

## Scope-outs (documented in B6, not built)
- Figma MCP tools for the agent. The orchestrator fetches design values once
  instead, so no write tools and no read quota are spent by the agent.
- A shipped capture/diff helper.
- A ui-auditor verdict in the `pr_qa_gate` hook.
- Codex emission.
- Non-web UIs (native and mobile apps).
- Store retention / pruning (R4). Follow-up: a repo-hygiene entry for `<common-dir>/nescio-qa/ui/`.
- A LINDDUN threat model of the capture surface (R3 covers the concrete leaks).

## Decisions
- **D1.** On-disk name `ui-auditor`, classical alias `zeuxis`, confirmed in round 3.
- **D6.** For pasted design images, the orchestrator asks for a file path, the
  design width and the DPR.
- **DB1.** The report lives at `docs/reports/YYYY-MM-DD-HHMM-ui-<topic>.md`. That is
  tracked, but exempt under D12, so the gate is unaffected. The report header is
  `Commit/Tree/Verdict`, using the reviewer's derivation rules. The agent never
  runs `record_qa_verdict.py`.
- **DB2.** Store root: `$(git rev-parse --path-format=absolute --git-common-dir)/nescio-qa/ui/<YYYY-MM-DD-HHMM>-<topic>/`.
  Report links are relative to `<common-dir>/nescio-qa/`.
- **DB3.** Verdict mapping is the reviewer's rule set.
  - Design deviations measured against Figma values may be `[VERIFIED]`.
  - Image-only deviations are capped at `[INFERRED]` and tagged `approximate`.
    A model-judgment-only finding is `[UNVERIFIED]`.
  - A pixel-diff ratio alone never raises confidence. Font rendering makes a
    nonzero diff near-certain.

## TODOs

- [ ] B2. [impl] Charter `agents/ui-auditor.md`
  **Complexity**: complex (new pattern: the first agent that runs a process and a
  browser, plus privacy rules) · **Placement**: subagent · **Checkpoint**: CI is
  green only after B3.
  **What to do:**
  1. **Frontmatter:**
     - `name: ui-auditor`;
     - a description of at least 40 characters. It ends: "Distinct from `reviewer`
       (code audit), `qa-guard` (CI checks) and `vision` (media extraction)."
     - `model: claude-opus-5-5`, `effort: medium`;
     - `tools: Read, Write, Bash, Grep, Glob`. No Edit, no MCP, no Figma tools.
  2. **Boundaries:**
     - `Hard file boundary:` it writes only its report and its own screenshots
       and diffs in the store. The sentence names "report".
     - The `Hard shell boundary:` paragraph copied from `reviewer.md` L21–29. It
       must contain the terms never, delet, `mktemp -d` and exact path.
     - Carve-outs as separate sentences. They are **write-only**; none permits a
       deletion:
       - the Playwright browser cache;
       - the npm cache;
       - the dev server's own build caches;
       - its own run directory in the store.
     - Its only deletion is its own `mktemp -d`, removed by the exact path.
  3. **Required inputs.** If one is missing, return `BLOCKED` and name it.
     - The dev-server command plus a free, dedicated port.
     - Or a running URL to use as-is. That is accepted only for a localhost
       origin, or when the orchestrator states the environment is a sandbox;
       otherwise `BLOCKED` (R3).
     - Auth: a test account, or a storageState file outside the repo.
     - Seed data.
     - Viewports: the design widths plus one mobile width.
     - Theme and locale.
     - Flows to walk.
     - Design sources: `.sisyphus/design/<name>.md` and/or image files, each with
       width and DPR.
  4. **Privacy:**
     - Synthetic seed data only. Given a production or staging copy with real
       users, return `BLOCKED`.
     - Credentials are never copied into the store, the screenshots or the report,
       and never printed.
     - Report links are store-relative.
     - **Captured data is redacted before it reaches the report** (R3):
       - strip query strings and fragments from every URL;
       - replace bearer/JWT/API-key-like tokens in console text with `[REDACTED]`.
     - No retention pruning (R4).
  5. **Setup:**
     - Never `npm install` in the product repo. Missing dependencies mean `BLOCKED`.
     - Install `playwright`, `pixelmatch` and `pngjs` into its own `mktemp -d`. It
       may reuse the product's own Playwright if one is already installed.
     - Check the Playwright version before using newer APIs (`ariaSnapshot`
       `boxes` needs 1.60 or later).
     - Confirm the served build comes from this worktree.
     - **Process lifecycle** (R1):
       - **Windows start.** Start via `powershell.exe -NoProfile -Command
         "(Start-Process … -PassThru -WindowStyle Hidden …).Id"`, with logs in the
         `mktemp -d`. That gives the real root PID; `$!` in Git Bash is an MSYS
         PID.
       - **Elsewhere.** `setsid` / a new process group.
       - Write `server.pid` into its store run directory before the first flow.
       - **Stop, Windows.** `MSYS_NO_PATHCONV=1 taskkill /T /F /PID <pid>`. Git
         Bash otherwise rewrites `/T` into a drive path.
       - **Stop, elsewhere.** Kill the process group.
       - Then confirm the port is free (`netstat -ano`, or `lsof -i`).
       - Kill only that PID's tree, never by name or by port owner.
  6. **Mode 1, Playtest:**
     - walk the flows;
     - capture console errors, `pageerror`, `requestfailed` and responses with
       status 400 or above;
     - check keyboard reachability and focus;
     - check the empty, loading and error states;
     - take an `ariaSnapshot`.
  7. **Mode 2, Design fidelity: measure first.**
     - Compare computed styles against design values and tokens, and element boxes
       against the design geometry.
     - Screenshots:
       - fixed viewport and `deviceScaleFactor`;
       - `animations:'disabled'`;
       - wait for `document.fonts.ready`;
       - mask dynamic regions.
     - Run pixelmatch (threshold 0.1) on same-size images only. Crop or pad, never
       stretch, and report any size mismatch. The diff ratio is triage, not a
       verdict.
     - Use model judgment only for coarse layout and hierarchy.
     - Image-only findings are labelled `approximate`.
  8. **Report:** per DB1–DB3, with the reviewer's severity and confidence scheme.
     - Sections:
       - Playtest;
       - Design Fidelity (a table of property | expected | actual | source |
         delta);
       - Artifacts (store-relative links);
       - Cleanup (PID killed, port free, scratch dir removed).
  9. Under 260 lines.
  **Files**: `agents/ui-auditor.md` (new).
  **Acceptance**:
  - The frontmatter follows the conventions.
  - `tests/test_claude_md_model_ids.py` is green.
  - The roster tests are red until B3 lands.

- [ ] B3. [impl] Register the agent across the roster (completes the B2 checkpoint)
  **Complexity**: simple · **Depends**: B2
  - **`scripts/_crew_common.py`:**
    - `PAIRS` += `("ui-auditor","zeuxis")`;
    - `PAIR_RATIONALE["ui-auditor"]` = "the painter whose grapes fooled the
      birds — judged by whether the rendering matches the real thing";
    - `WRITE_BOUNDED` += `"ui-auditor"`, and extend the comment;
    - `BOUNDARY_SCOPE_TERMS["ui-auditor"] = inclusion("report")`;
    - `SHELL_BOUNDED` += `"ui-auditor"`;
    - the `renamed_agents` docstring becomes "twelve … ten PAIRS".
  - **Pins:**
    - `tests/test_agent_definitions.py`: the `WRITE_BOUNDED` literal near L729;
    - `tests/test_apply_theme.py`: `ThemeNamePinTest.EXPECTED_PAIRS`;
    - any count or roster literal the suite reports red after these edits. Fix
      only the literal.
  - **Validator-found reds** (see the revision log):
    - `test_gen_theme` pair count → 10;
    - `docs_site/docs/index.md` "sixteen" → "seventeen";
    - regenerate `docs_site/docs/agents.md`;
    - `test_gen_catalog.THEMED_AGENTS` += `zeuxis`, count → 12;
    - the stale "eleven/nine" comments.
  - **Codex:** in `harnesses/codex/mapping.toml` `[exclude]`, add `ui-auditor =
    "Not in the v1 subset: dispatched only from the orchestrator's VERIFY phase,
    which Codex does not have."`
  - **Catalog and diagram:**
    - `docs_site/catalog_groups.py` Verify bucket → `["qa-guard", "ui-auditor",
      "reviewer"]`;
    - `brand/make_diagrams.py` `CREW_GROUPS` VERIFY: add `("ui-auditor", "playtests
      the running UI; measures it against the design")` between them;
    - re-run `python brand/make_diagrams.py`, then copy the tokenised SVG as
      `CrewRosterTest` describes.
  - **Acceptance:**
    - all six CI checks are green;
    - in a `mktemp -d` copy, `scripts/apply_theme.py` round-trips `ui-auditor.md`
      ↔ `zeuxis.md`.

- [ ] B4. [impl] Orchestrator VERIFY Step 2a: the UI gate
  **Complexity**: standard · **Depends**: B2 (interface only); runs in parallel
  with B3.
  **What to do** in `agents/orchestrator.md`: a new `### Step 2a: UI Audit`
  heading between "Commit the fixes" (end of Step 1, about L724) and
  `### Step 2: QA Audit`. The gate wording follows the librarian gate (L82–93).
  Net growth is under 40 lines:
  1. **Gate question.** "Did this change touch user-facing UI in a repo with a
     runnable front end?" If not, skip it in one line.
  2. **Assemble the B2 inputs** and ask the user for any that are missing:
     - **Figma link:** call `get_design_context` and `get_variable_defs` once, and
       save the values to `.sisyphus/design/<name>.md`. This avoids the read quota;
       with no quota left, fall back to images.
     - **Pasted images:** ask for paths, width and DPR (D6).
     - **Seed data:** state that it must be synthetic.
  3. **Dispatch `ui-auditor`**, with the brief digest.
     - **Route by confidence** (R2):
       - `[VERIFIED]`/`[INFERRED]` Critical or Major findings become builder fix
         tasks, unless the plan or the user made the deviation intentional.
       - `approximate`, `[UNVERIFIED]` and intent-conflicting findings go to the
         user at Step 3.
     - After fixes, re-run Step 1 (`qa-guard` + audit + commit), then re-run the
       auditor.
     - At most 2 fix rounds, then present.
     - **Recovery.** If the report has no Cleanup section, kill the PID in
       `server.pid` the same way.
     - The report is exempt from the gate; commit it alongside the reviewer's.
  4. **DISCOVER:** add one line telling the orchestrator to record the design
     sources and UI-run inputs for UI-facing tasks.
  5. **Step 3 presentation:** add one line for the UI audit result.
  **Acceptance**:
  - `TestOrchestratorWiring` and the `docs_site` tests are green.
  - Step 2a sits between Step 1 and Step 2.

- [ ] B5. [test] `tests/test_ui_auditor_charter.py` and `tests/test_roster_name_collisions.py`
  **Complexity**: standard · **Agent**: test-writer · **Depends**: B3, B4
  - **Charter pins:**
    - the exact tool set: no `mcp__`, no Edit, no Figma tool names;
    - model and effort;
    - each required input and `BLOCKED`;
    - "never" near `npm install`;
    - the process lifecycle: `Start-Process`, `-PassThru`,
      `MSYS_NO_PATHCONV=1 taskkill /T /F /PID`, `server.pid`, the port check;
    - `mktemp -d`;
    - the store path `nescio-qa/ui/`;
    - the privacy rules:
      - synthetic seed;
      - store-relative links;
      - credentials kept out;
      - query-string stripping and token redaction;
      - the localhost/sandbox rule for an as-is URL;
    - the carve-outs are write-only, and the charter contains no prune instruction;
    - `approximate`;
    - the same-size rule (never stretch);
    - no `record_qa_verdict` invocation.
  - **Orchestrator pins:**
    - the `### Step 2a: UI Audit` heading, ordered after Step 1 and before Step 2;
    - confidence routing, the 2-round cap, re-running Step 1 after fixes, and
      `server.pid` recovery;
    - `.sisyphus/design/` and `get_variable_defs` are mentioned;
    - `ui-auditor` is dispatched.
  - **Collision guard:**
    - No functional roster name may contain another roster name as a
      `\b`-delimited token, except the `TIERED_AGENTS` variants.
    - Prove the guard fails on a local list containing `ui-reviewer`.
  - Tests go through `themed_name`, so they pass under both themes, matching the
    existing tests.

- [ ] B6. [docs] Document the agent
  **Complexity**: simple · **Agents**: doc-researcher (in parallel with B2) →
  doc-writer (VERIFY Step 0)
  - **README:**
    - the agent table;
    - the theme table;
    - the boundary prose;
    - the Codex note.
  - **`docs_site`:**
    - the agent and lifecycle prose;
    - a VERIFY UI audit mention;
    - `gen_lifecycle.py` edits must be net-zero lines.
  - **Policies to state:**
    - the Figma quota fallback;
    - the privacy rules;
    - the scope-outs.
  - **Acceptance:**
    - the `docs_site` tests are green;
    - no bare `#N`.

## Execution strategy
| Wave | Tasks | Notes |
|---|---|---|
| 1 | B2 (archimedes), B6 research (callimachus) | B2 alone writes code |
| 2 | B3 (archimedes-simple), B4 (archimedes-standard) | Different files, run in parallel. CI is green after this wave |
| 3 | B5 (euclid) | Then the regression gate |
| VERIFY | Step 0: B6 doc-writer → Step 1: cato → live smoke → Step 2: pyrrho + recorder | The pyrrho instructions are inline, because the installed crew predates PR A |

## Success criteria
- `zeuxis` / `ui-auditor` appears under both themes, in the catalog, in the
  diagram and in the README.
- **Live smoke:**
  1. Set up a `mktemp -d` fixture with:
     - a static page with a button whose colour differs from the design, and a
       heading that matches;
     - a reference PNG;
     - a one-value `smoke.md` design file giving the button colour and the heading
       font size.
  2. The agent is given the server **command**, not a running server. The command
     spawns a child: `npx --yes http-server -p <port>`, or a
     `cmd /c python -m http.server` wrapper. The agent must therefore run its own
     start/kill lifecycle.
  3. It runs its charter as `general-purpose` with the charter inline. The tool
     allowlist is not enforced that way; the PR says so.
  4. **Pass conditions:**
     - the button mismatch is reported from the computed style, `[VERIFIED]`
       against `smoke.md`;
     - the heading is **not** flagged (negative control);
     - afterwards, no process from the run is alive and the port is free;
     - nothing new exists in the repo or the store beyond the report and the
       run's screenshots and PID file;
     - the report links are store-relative.
- All six CI checks are green.
- A reviewer verdict of PASS or PASS_WITH_FINDINGS is recorded for HEAD.
- The PR body explains the one-pass-behind themed sync, and has no bare `#N`.
