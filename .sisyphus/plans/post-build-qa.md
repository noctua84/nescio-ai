# Post-build QA: mandatory QA gate before PR (A) + UI/design auditor `zeuxis` (B)

## Revision log (round 2)
Applied after `validator` returned OKAY and `socrates` returned material objections. Task IDs are kept where possible.

**Scope**
- **A1 and B1 removed.** The `install.py` and `_crew_common.py` extractions are out of scope. PR A uses the module-gate growth allowance. PR B adds a `Module-check:` line, because `_crew_common.py` crosses 400. Both refactors are listed under Out-of-scope follow-ups.
- **A3 no longer touches `check_file_guard.py`.** The new parser carries its own small command-word helper.

**Parser and gate robustness**
- **Prefilter tightened (A3).** It now requires a `gh`/`gh.exe` token, followed by `pr create`, or by `api` with `pulls`.
- **Override detection (A3/A7).** A single regex runs over the raw command text and over the `--body-file` content, not only over a parsed body token.
- **`ParseError` (A7).** It now means "PR creation positively identified, structure unreadable". The gate then still evaluates the HEAD tree of the event cwd. Any other parser exception is allowed, with a stderr note.
- **Matcher (A8).** Anchored to `^(Bash|PowerShell|mcp__.*__create_pull_request)$`. A8 also checks the hooks `if` condition.

**Override honesty**
- **Deny message (A7).** It states that running the reviewer is the remedy, and that an override needs the user's explicit words.
- **New A10 + TA6.** A SessionStart nudge surfaces logged overrides.

**Recorder (A5)**
- **Dirty check.** It fails only on dirty paths that overlap `merge-base..HEAD`.
- **Base resolution.** It tries `origin/<b>` first, then the local ref (also in A7).

**Exemptions (A2)**
- Narrowed. `docs/` is exempt only for doc extensions.

**Report parsing (A2/A4/A5)**
- **Lenient parser.** It skips fenced blocks, accepts confidence tags with or without brackets, and matches `Status:` by prefix.
- **Severity Summary.** A mismatch is now a warning.
- **Recorder output.** It prints the parsed findings table.
- **Re-review reports.** They get a time suffix in the file name.
- **D11 (new, needs user confirmation).** UNVERIFIED-only Critical/Major findings stay PASS_WITH_FINDINGS. The recorder warns, and the record stores `unverified_blockers`.

**Orchestrator (A6)**
- **PR body.** DELIVER opens PRs with `--body-file <tmpfile>`.
- **This PR's own VERIFY.** See Execution Strategy.

**Other changes**
- **A7.** It resolves `store_dir` before logging an override, and skips logging when it is None.
- **TA3.** Rows 30–38 added; the exemption rows are updated.
- **B2 privacy.** Synthetic seed data only. Store retention is 30 days. Report links are store-relative. Credentials never reach the store or a report.
- **B2 + B3 checkpoint.** The two form one CI-green checkpoint: the roster and Codex tests are red between them.
- **Naming.** `ui-auditor` / `zeuxis` is provisional until the user confirms.

## TL;DR
> Two PRs. **PR A** adds a global PreToolUse hook (`hooks/pr_qa_gate.py`). It
> denies opening a PR (`gh pr create`, `gh api … pulls` POST, GitHub MCP
> `create_pull_request`, drafts included) unless one of these holds:
> - the proposed tree has a PASS / PASS_WITH_FINDINGS verdict from the reviewer
>   (`pyrrho`);
> - the delta is plans, memory or docs prose only;
> - the PR carries a logged `QA-Override: <reason>` line.
>
> Logged overrides are surfaced again at the next session start. The reviewer
> gains pass 7 (plan conformance) and pass 8 (performance), a machine-checkable
> report header, and a recorder script. The orchestrator commits everything before
> review, so the reviewed tree is the shipped tree.
>
> **PR B** adds `zeuxis` (`ui-auditor`, provisional name). It is a read-only UI
> auditor that playtests a running UI with Playwright via Bash and measures it
> against design values. It runs in VERIFY before the reviewer, behind a "touches
> UI" gate. Start PR B from `main` after PR A merges.

## Context
- **Discovery Brief:** `.sisyphus/discovery/post-build-qa.md`. Its "Decisions",
  "Analysis outcomes" and "Scope decisions" sections are binding. Do not re-derive
  them.
- **Global install:** `install.py` symlinks `agents/`, `hooks/`, `scripts/` and the
  rest into `~/.claude`, and wires hooks into `~/.claude/settings.json`. The gate
  therefore fires in every repo, so exemptions are automatic and there is no
  per-repo opt-in.
- **Architecture:** `CLAUDE.md` `## Architecture` declares no shape, so the crew
  follows the existing structure. The defaults apply: module tripwire 400 lines,
  test tripwire 800 lines. The CI module gate asks for a `Module-check:` line only
  on files that are new and over the tripwire, files that cross it, and files that
  grow by at least min(150 lines, 25%).
- **Patterns to copy:**

  | Pattern | Where |
  |---|---|
  | Guard hook | `hooks/planner_spawn_guard.py`: `evaluate(event) -> str\|None`; `main()` prints the `hookSpecificOutput` deny and exits 0, or exits 2 on an internal error |
  | Shell splitting | `_split_segments` and `_WRAPPERS` in `hooks/shell_write_targets.py`; tokenising as in `check_file_guard._check_bash_segment` |
  | SessionStart nudge composition | `hooks/harvest_nudge.py:main` calls `trigger_nudge(event)` and `dream_nudge(event)` (L192–200) |
  | Install wiring | `install.wire_planner_spawn_guard_hook` |
  | Scripts importing hooks | `scripts/begin_harvest.py:54` |
  | Hook tests | `tests/test_planner_spawn_guard.py` (JSON event fixtures) |

- **CI checks:**
  - `PYTHONPATH=scripts python -m unittest discover -s tests -v`
  - `uvx ruff@0.16.10 check .`
  - `python -m unittest discover -s docs_site -p "test_gen_*.py" -v`
  - `python -m unittest discover -s docs_site -p "test_site_*.py" -v`
  - `python -m unittest discover -s harnesses -v`
  - `python scripts/gen_codex_agents.py --check`
- **Commits:** prefix them `[impl]`, `[test]`, `[docs]` or `[chore]`. PR titles use
  conventional commits. Never write a bare `#N` or `Refs #N`.

### Over-tripwire files this plan touches
| File | Lines | Handling |
|---|---|---|
| `install.py` | 1140 | A8 adds about 30 lines. That is under the growth threshold, so the gate only lists it. The extraction is a follow-up |
| `scripts/_crew_common.py` | 399 | B3 pushes it over 400 ("crossed"). PR B's body carries `Module-check: _crew_common.py crossed by roster entries; access-policy extraction filed as follow-up`. The extraction is a follow-up |
| `agents/orchestrator.md` | 968 | Accepted: a charter is one prompt with no include mechanism. Growth is under 150 lines per PR |
| `README.md` | 402 | Prose. A few rows are added |
| `docs_site/gen_lifecycle.py` | 409 | Prose edits must be net-zero lines |
| `brand/make_diagrams.py` | 673 | B3 adds one data tuple |
| `tests/test_agent_definitions.py`, `tests/test_install_hooks.py` | over 800 | Edit pinned literals only. New tests go in new files |

## Decisions taken in this plan (flagged for the coordinator)
- **D1 (provisional, pending user confirmation).** The functional name is
  `ui-auditor`, not `ui-reviewer`.
  - `apply_theme._rename` applies the PAIRS rules in order as `\b…\b` regexes,
    and `-` counts as a word boundary.
  - The `("reviewer","pyrrho")` rule would therefore rewrite `ui-reviewer` to
    `ui-pyrrho`.
  - The classical alias stays `zeuxis`.
  - If the user wants `ui-reviewer`, it must come before `reviewer` in PAIRS, and
    B5's collision test becomes an ordering test.
- **D2.** The Documentation Update moves to VERIFY Step 0, ahead of `qa-guard`,
  so the CI checks also cover the doc commits.
- **D3. Override first.** A valid `QA-Override:` line allows the PR before the gate
  evaluates any verdict.
- **D4.**
  - Unresolvable `--head`/`head`: deny, and the message names the override.
  - Missing git binary: deny.
  - cwd not in a git repo: allow, with a stderr note.
- **D5. Positive identification gates fail-closed.**
  - `ParseError` is raised only when the fallback regex
    `(^|[\s;&|(/\\])gh(\.exe)?\s+pr\s+create\b` matches text whose structure
    could not be parsed. The gate then evaluates `HEAD` of the event cwd against
    the default base, and takes the override from the raw text.
  - Every other exception inside the parser: allow, with a stderr note.
  - Exceptions after positive identification: exit 2.
- **D6.** The orchestrator cannot write binary images. For a pasted design image
  it asks the user for a file path, the design width and the DPR.
- **D7. The verdict is derived from the report.** The helper parses the report,
  and the reviewer's `**Verdict:**` must equal the derived value. Findings whose
  `Status:` starts with `Fixed` are not counted.
- **D8.** The shared module lives at `hooks/qa_verdict_store.py`.
- **D9.** Every exemption diff uses `git diff --no-renames --name-only`.
- **D10.** Matcher: `^(Bash|PowerShell|mcp__.*__create_pull_request)$`, provided
  A8 confirms regex semantics. Otherwise use the explicit names
  `Bash|PowerShell|mcp__github__create_pull_request` and document the gap.
- **D11 (needs user confirmation).** UNVERIFIED-only Critical/Major findings give
  PASS_WITH_FINDINGS, consistent with `reviewer.md` L175. The recorder prints a
  prominent warning, the record stores `unverified_blockers: N`, and the A10 nudge
  mentions it. The alternative is to treat them as FAIL.
- **D12. Exempt paths.**
  - Everything under `.sisyphus/` and `memory/`.
  - Under `docs/`, only files with the extensions `.md .mdx .rst .txt .png .jpg
    .svg`, so code in a deployed docs app stays gated.
  - Nothing else, and never by extension outside `docs/`.
- **D13.** The override nudge (A10) plugs into the existing SessionStart hook,
  `harvest_nudge.py`, the way `dream_nudge` and `trigger_nudge` do. No new hook
  process and no `install.py` change are needed. If the coordinator wants a
  standalone hook, add a `wire_qa_override_nudge_hook` to A8.

## Work Objectives
- **A.** No PR leaves a Claude Code session without a QA verdict for the exact tree
  it proposes. The only exceptions are an exempt delta or a visible, logged
  override, and every override is re-surfaced at the next session start. The
  reviewer also checks plan conformance and performance, and the reviewed state
  equals the pushed state.
- **B.** A UI change is playtested and measured against its design before the
  reviewer runs and before a human sees it.
- **Scope-outs** (documented in A9/B6, not built):
  - the GitHub web UI;
  - `gh` run outside a Claude Code tool call (user terminal, aliases, scripts);
  - CI-opened PRs (release-please, `github-action/…/open-learning-prs.sh`);
  - Codex CLI, which has no hooks;
  - pushes to an already-open PR;
  - patch-id/rebase tolerance;
  - a zeuxis verdict in the hook;
  - a shipped capture helper;
  - Figma MCP tools for zeuxis.

  The gate is a guardrail against an accidental skip, not a security control.

## Out-of-scope follow-ups (candidate `refactor:` PRs, not in A or B)
- Extract hook wiring from `install.py`, which is 1140 lines, into
  `scripts/_hook_interpreter.py` and `scripts/_hook_wiring.py`, re-exporting from
  `install.py`.
- Extract the access-policy sets (`CODE_WRITERS` … `SHELL_BOUNDARY_TERMS`) from
  `scripts/_crew_common.py` into `scripts/_crew_access.py`, re-exporting from
  `_crew_common.py`.
- Share one command-word helper between `check_file_guard.py` and
  `pr_command_parse.py`.

## Verification Strategy
- **[impl] tasks** keep the full CI suite green and own any existing test they turn red.
- **[test] tasks** go to `test-writer`, written against the interfaces specified
  here.
- **Hook behaviour** is proven by JSON event fixtures against throwaway git repos.
  Each repo has a bare `origin`; no network is used.
- **Manual QA:**
  - pipe fixture JSON into `python hooks/pr_qa_gate.py`;
  - run `python install.py --dry-run`.
- **PR B** gets a live smoke run (see Success Criteria).

## Execution Strategy
- **PR A**, on this worktree's branch `claude/qa-agent-playtesting-design-7929b2`:

  | Wave | Tasks | Notes |
  |---|---|---|
  | A-1 | A2, A3, A4, A6 | All in parallel |
  | A-2 | A5, A7, A10 | All need A2; A7 also needs A3 |
  | A-2 tail | A8 | Needs A7 |
  | A-3 | TA1–TA6 | `[test]` |
  | A-4 | A9 | Docs |

- **PR A's own VERIFY.**
  - `~/.claude` points at the installed checkout, not this worktree. The installed
    reviewer charter and `~/.claude/scripts` are therefore the old ones.
  - The orchestrator passes the new reviewer instructions inline: passes 7–8, the
    header and the recorder.
  - It runs the recorder from this worktree:
    `python <worktree>/scripts/record_qa_verdict.py --report <path>`.
  - The hook is not active until the user re-runs `python install.py` after merge.
- **PR B** is placed as `spawn` as a whole: a new branch from `main`, started
  after PR A merges.
  - Why: both PRs edit `orchestrator.md` VERIFY, `README.md`, the `docs_site`
    prose and the roster tests, and B's Step 2a sits between A's Step 1 and Step 2.
  - After `install.py` is re-run, PR B is the first PR the gate checks.
  - Waves:

    | Wave | Tasks | Notes |
    |---|---|---|
    | B-1 | B2 → B3 (sequential, one CI-green checkpoint), B4 in parallel | Roster and Codex tests are red after B2 until B3 lands; do not run the full suite between them |
    | B-2 | B5 | `[test]` |
    | B-3 | B6 | Docs |

- Every task is placed as `subagent` unless stated otherwise.

---

## TODOs — PR A: mandatory QA gate

- [ ] A2. [impl] Shared verdict store `hooks/qa_verdict_store.py`
  **Complexity**: standard · **Placement**: subagent
  **What to do**: Stdlib only. This is the interface TA1 tests.
  - **Exempt paths (D12):** `is_exempt(path) -> bool` over repo-relative POSIX
    paths. `EXEMPT_DIRS = (".sisyphus/", "memory/")`,
    `DOCS_DIR = "docs/"` and
    `DOC_EXTS = (".md", ".mdx", ".rst", ".txt", ".png", ".jpg", ".svg")`.
    The extension match is case-insensitive.
  - **Verdicts:** `VERDICTS = ("PASS", "PASS_WITH_FINDINGS", "FAIL")`.
  - **Store location:** `store_dir(cwd) -> Path | None` runs
    `git rev-parse --path-format=absolute --git-common-dir` and appends
    `/nescio-qa`. Older git falls back to resolving a relative path against `cwd`.
    Return None when `cwd` is not in a repo. Every subprocess gets `timeout=3`.
  - **Base resolution:** `resolve_ref(cwd, name) -> sha | None` tries
    `refs/remotes/origin/<name>` first, then `refs/heads/<name>`.
    `default_base(cwd)` tries `refs/remotes/origin/HEAD`, then `origin/main`,
    then `origin/master`.
  - **Records:**
    - `record_path(store, tree)` is `<store>/<tree>.json`.
    - `write_record` writes atomically (tmp file + `os.replace`).
    - `read_record` returns None for a malformed record, a record with a wrong
      schema, or an unknown verdict.
    - Record fields: `{schema:1, sha, tree, verdict, report_path (absolute),
      counts, unverified_blockers, ts}`. `counts` is keyed by
      `critical|major|minor|info` × `verified|inferred|unverified`.
  - **Report header:** `parse_report_header(text)` reads `**Commit:**`,
    `**Tree:**` and `**Verdict:**`. Bold markers and surrounding whitespace are
    optional.
  - **Findings:** `parse_findings(text) -> list[Finding(severity, confidence, status, title)]`,
    deliberately lenient:
    - Skip fenced code blocks (``` and ~~~).
    - Heading: `### [SEV] …` or `### SEV: …`, case-insensitive.
    - Confidence: `VERIFIED|INFERRED|UNVERIFIED`, with or without brackets.
    - `Status:` is matched by prefix, so `Fixed (in abc123)` counts as Fixed.
    - A finding without a confidence tag raises `ReportError`.
  - **Verdict derivation:** `derive_verdict(findings)` ignores Fixed findings.
    - FAIL: any Critical/Major tagged VERIFIED or INFERRED.
    - PASS_WITH_FINDINGS: any Minor, or any Critical/Major tagged UNVERIFIED (D11).
    - PASS: anything else.
  - **Helpers:** `count(findings)` and `unverified_blockers(findings)`.
  - **Integrity:** `verify_integrity(rec) -> str|None` returns a reason when the
    report is missing or its header does not match the record.
  - **Overrides:** `append_override(store, entry)` appends a JSON line to
    `<store>/overrides.log`. It never raises: on `OSError` it writes to stderr.
  **Files**: `hooks/qa_verdict_store.py` (new, under 350 lines; amended 2026-12-25:
  404 lines in the build, 4 over the 400-line module tripwire. The growth is the
  fail-closed git handling the first review asked for (`_run_git`, `_first_line`,
  `locate_store`, a wider `resolve_ref`). Module-gate verdict, recorded in
  244b72f: cohesive — the verdict store and the git lookups it needs; splitting
  the git helpers out is noted as a follow-up, not done now)
  **Acceptance criteria**:
  - The module matches the interface above.
  - Every function apart from `parse_findings` is total.
  - ruff is green.
  **QA Scenarios**:
  - From a REPL, round-trip a record and corrupt it: `read_record` returns None.
  - `derive_verdict` on a report whose Critical finding sits inside a fenced block
    ignores that finding.

- [ ] A3. [impl] PR-command parser `hooks/pr_command_parse.py`
  **Complexity**: standard · **Placement**: subagent
  **What to do**: Pure parsing. The only I/O is reading `--body-file`. Leave
  `check_file_guard.py` untouched; write a local `_command_word(words)` helper of
  about 10 lines that skips `VAR=x` prefixes and `_WRAPPERS`.
  - **Prefilter:** `is_candidate(event) -> bool`. It must never raise, so wrap it
    in `try/except Exception: return False`. It returns True when either holds:
    - `tool_name` is `Bash` or `PowerShell`, and the command matches the
      precompiled case-insensitive regex
      `(?:^|[\s;&|(`'"/\\])gh(?:\.exe)?\s+(?:pr\s+create\b|api\b[^\n]*\bpulls\b)`.
      So `gh pr view/list/merge/checks` and `~/github/...` never reach the parser.
    - `tool_name` matches `^mcp__.+__create_pull_request$`.
  - **Parse:** `parse(event) -> list[PrRequest]` with
    `PrRequest(kind, cwd, head, base, body_file_text, draft)`.
    - It returns `[]` when no PR is being created, including `gh pr create --help`
      or `-h`.
    - It raises `ParseError` only in the D5 case. Unexpected exceptions propagate,
      and the gate allows them (A7).
  - **Bash:**
    - Split with `_split_segments(powershell=False)`, then tokenise with `shlex`
      as `check_file_guard` does.
    - Track cwd: `cd X` and `pushd X` resolve against `event["cwd"]`. `cd` with no
      argument, `cd -` and `$VAR` arguments fall back to the event cwd.
    - The command word is `gh` or `gh.exe`.
  - **PowerShell:** split with `powershell=True`. `cd`, `Set-Location`, `sl`,
    `pushd`, `chdir`, and the `-Path`/`-LiteralPath` forms move the cwd.
  - **`gh pr create` flags:**
    - `--head/-H` and `--base/-B`, in both `--x v` and `--x=v` form. Strip an
      `owner:` prefix from the head.
    - `--draft/-d`.
    - `--body-file/-F <path>`: read it relative to the tracked cwd as UTF-8 with
      `errors="replace"`. `-` or an unreadable file leaves no text.
  - **`gh api`:** it creates a PR when the first positional argument matches
    `(^|/)pulls/?$`, and the request is a POST. POST means either `-X/--method POST`,
    or no `-X` together with any of `-f/-F/--field/--raw-field/--input`. Take
    `head=` and `base=` from the fields.
  - **MCP:** `head`, `base` and `body` come from `tool_input`; cwd is
    `event["cwd"]`.
  - **Override:** `find_override(text) -> str|None` is one regex, `QA-Override:[ \t]*([^\r\n]*)`.
    - Strip trailing quote characters, `)`, `EOF` and whitespace from the capture.
    - Return the reason even when it is short.
    - The gate applies it to the **raw command text**, to each `body_file_text`,
      and to the MCP `body`.
  **Files**: `hooks/pr_command_parse.py` (new, under 400 lines)
  **Acceptance criteria**:
  - The interface matches the spec above.
  - The prefilter does exactly one regex search per call.
  - `check_file_guard.py` and `shell_write_targets.py` are unchanged.
  - ruff is green.
  **QA Scenarios**: From a REPL:
  - `parse` on `cd ../x && GH_TOKEN=1 gh pr create --draft --base main -F body.md`
  - `is_candidate` returns False for `cd ~/github/x && ls` and for `gh pr view 3`
  - `parse` on `gh pr create --help` returns `[]`

- [ ] A4. [impl] Reviewer charter: passes 7–8, verdict header, recorder, re-review mode
  **Complexity**: standard · **Placement**: subagent
  **What to do** in `agents/reviewer.md`:
  1. **Pass 7: Plan Conformance.**
     - Add a `## Plan Conformance` table: task | criterion | Met/Partial/Missing |
       evidence.
     - A missing planned deliverable is a finding: Major if user-visible or
       contract behaviour is missing, otherwise Minor.
     - Unplanned changes are findings, Minor by default.
     - With no plan, the section reads `N/A — no plan provided`. That is never a
       finding, and never a FAIL by itself.
  2. **Pass 8: Performance.** Evidence-based, with no benchmarking. Look for:
     - N+1 queries, and unbounded loops, queries or collections;
     - missing pagination;
     - quadratic work on input the user controls the size of;
     - synchronous I/O on hot paths;
     - in UI code: re-render storms, whole-library imports, long lists that are not
       virtualised, layout thrash.
  3. **Report header**, after `**Scope:**`:
     - `**Commit:**`, the full HEAD sha;
     - `**Tree:**`, the `HEAD^{tree}` sha;
     - `**Verdict:**` with the A2 rules quoted.
     - Write `**Verdict:** NONE — <reason>` when the target is not the clean HEAD
       of this checkout (a PR at another ref, or a range that does not end at HEAD),
       and do not run the recorder.
     - Add `Open` and `Fixed` to the Status values.
  4. **Recording.** After saving, run
     `python "$HOME/.claude/scripts/record_qa_verdict.py" --report <path> [--base <b>]`.
     - Exit 0: quote its output.
     - Exit 1: fix what it names and re-run. Never change findings to obtain a
       verdict.
     - Exit 2: report the error.
  5. **Scoped re-review mode** (`Re-review of: <prior report>`):
     - Audit the commits since the prior `**Commit:**`, plus every prior
       Critical/Major finding, marked `Fixed` or `Open`.
     - Write a **new** report at `docs/reports/YYYY-MM-DD-HHMM-<topic>.md` so it
       never overwrites the prior one.
  6. **Boundary carve-outs**, added as separate sentences:
     - The `Hard file boundary:` sentence still contains "report".
     - The `Hard shell boundary:` paragraph keeps `never`, `delet`, `mktemp -d` and
       `exact path`.
     - The carve-out: "Running `record_qa_verdict.py` is the one sanctioned write
       outside your report: it writes an untracked record under the git common dir."
  7. Regenerate Codex with `python scripts/gen_codex_agents.py`. If the helper path
     in `harnesses/codex/agents/reviewer.toml` does not survive the `scripts/`
     substitution sensibly, add a `[[rewrites]]` entry.
  **Files**: `agents/reviewer.md`, `harnesses/codex/agents/reviewer.toml`, possibly `harnesses/codex/mapping.toml`
  **Acceptance criteria**:
  - `TestEditPermissions`, `TestShellBoundary` and `TestToolAllowlists` are green.
  - `gen_codex_agents.py --check` and the `harnesses` tests are green.
  - The charter is under 300 lines.
  - The CLI usage matches A5.
  **QA Scenarios**: grep the charter for `### 7.`, `### 8.`, `**Tree:**`,
  `record_qa_verdict.py`, `Re-review of:` and `HHMM`.

- [ ] A5. [impl] Verdict recorder `scripts/record_qa_verdict.py`
  **Complexity**: standard · **Placement**: subagent · **Depends**: A2
  **What to do**: CLI `record_qa_verdict.py --report <path> [--base <name>]`, run
  with cwd in the audited checkout.
  1. Put `hooks/` on `sys.path` (`begin_harvest.py:54` pattern) and import
     `qa_verdict_store`.
  2. Parse the report and print the parsed findings table: severity, confidence,
     status, title. A `ReportError` exits 1.
  3. Exit 1, with a one-line reason, when any of these holds:
     - Commit is not HEAD;
     - Tree is not `HEAD^{tree}`;
     - Verdict is NONE or not in `VERDICTS`;
     - Verdict differs from `derive_verdict` (print the derived value);
     - **dirty overlap:** a path from `git status --porcelain --untracked-files=all`
       is in `git diff --name-only <merge-base(base, HEAD)> HEAD` and is not
       exempt. Unrelated noise such as `.idea/` is ignored.
  4. Base resolution: `--base` via `resolve_ref`, else `default_base`. When neither
     resolves, any non-exempt dirty path fails, and the output says so.
  5. A `**Severity Summary:**` mismatch prints `WARNING` and does not fail.
  6. When `unverified_blockers > 0`, print a prominent banner:
     `WARNING: N Critical/Major finding(s) are UNVERIFIED — verdict is PASS_WITH_FINDINGS; resolve or confirm with the user.`
  7. Write the record and print
     `recorded <VERDICT> for tree <tree> (commit <sha>)`. Exit 0.
  8. Not a repo, or a usage error: exit 2.
  **Files**: `scripts/record_qa_verdict.py` (new, under 250 lines)
  **Acceptance criteria**:
  - It behaves as above.
  - It is idempotent.
  - ruff is green.
  **QA Scenarios**: In a scratch repo with a bare origin and a feature commit
  touching `src/a.py`:
  - with a correct report and an untracked `.idea/x`, it exits 0;
  - with `src/a.py` modified, it exits 1 "dirty".

- [ ] A6. [impl] Orchestrator flow: reviewed tree = shipped tree; reviewer non-skippable
  **Complexity**: standard · **Placement**: subagent
  **What to do** in `agents/orchestrator.md`:
  1. **VERIFY Step 0, Documentation Update.** Move the block at L756–782 out of
     DELIVER verbatim (D2).
  2. **End of Step 1, after the CI Gate Audit passes.**
     - Commit `qa-guard` fixes as `[chore] apply CI-gate fixes`. Stage only the
       paths listed by `git status --porcelain`; never use `git add -A`.
     - Confirm the tree is clean except for exempt paths.
     - Rewrite L652–653 ("PHASE 6 commits them wholesale").
  3. **Step 2 reviewer prompt.** Pass:
     - the plan path;
     - "audit the clean HEAD of `<branch>` in this checkout; write the
       Commit/Tree/Verdict header and run the recorder (with `--base <base>`)";
     - on fix rounds, `Re-review of: <prior report>`.

     Step 2 is **mandatory before any PR**, and `pr_qa_gate` enforces it.
  4. **Graceful Degradation (L935).** Replace the line with: "If the user wants to
     skip a phase → allow it, note the risk — except VERIFY Step 2 before a PR,
     which is skippable only through a `QA-Override: <reason>` line that quotes the
     user's own words."
  5. **DELIVER → Execute Delivery.**
     - Before the PR, the tree must hold only exempt paths. Committing the reviewer
       report is a report-only delta, which is allowed.
     - Any other change since the verdict needs a scoped re-review.
     - Write the PR body to a temp file outside the repo and open the PR with
       `gh pr create --body-file <tmpfile>`, which keeps parsing robust and the
       override readable.
     - The body states the verdict and links the report.
     - Add `QA-Override:` only on the user's explicit instruction.
     - Drafts are gated.
     - Pushes after the PR exists are not gated, so re-run the reviewer after
       pushing fixes.
  Net growth under 60 lines.
  **Files**: `agents/orchestrator.md`
  **Acceptance criteria**:
  - `tests/test_agent_definitions.py` and the `docs_site` generator tests are
    green.
  - No `## PHASE` heading is renamed.
  **QA Scenarios**:
  - VERIFY reads in order: Step 0 docs, then qa-guard, then the audit, then the
    commit, then the reviewer.
  - DELIVER uses `--body-file`.

- [ ] A7. [impl] The gate `hooks/pr_qa_gate.py`
  **Complexity**: standard · **Placement**: subagent · **Depends**: A2, A3
  **What to do**: Use the `planner_spawn_guard.py` structure.
  `evaluate(event) -> str|None`:
  1. If `is_candidate(event)` is false, return None. No git call is made on this
     path.
  2. `reqs = parse(event)`:
     - `ParseError` (D5): `reqs = [PrRequest(kind="unparsed", cwd=event cwd, head=None, base=None)]`.
     - Any other exception: print a stderr note and return None.
     - `[]`: return None.

     From here a PR creation is positively identified, and internal errors fail
     closed.
  3. For each request:
     - **Override.** Run `find_override` over the raw command, the body-file text
       and the MCP `body`.
       - A reason of 15 or more characters: resolve `store_dir(cwd)`. If it is not
         None, `append_override(store, {ts, repo toplevel, head sha best-effort,
         kind, reason})`; when it is None, skip logging. Then allow.
       - A shorter reason: deny with "reason too short".
     - **Repo.** If `store_dir(cwd)` is None, allow with a stderr note. A missing
       git binary is a deny (D4).
     - **Head.** No head means `HEAD`. Otherwise `refs/heads/<h>`, then
       `refs/remotes/origin/<h>`. Unresolvable is a deny that names the override.
     - **PR-level exemption.** Base is `resolve_ref(base)` or `default_base`. Take
       the merge-base. If `git diff --no-renames --name-only <mb> <head>` is empty
       or entirely `is_exempt`, allow. If the base is unresolvable, there is no
       exemption.
     - **Verdict for the head tree.** `read_record` + `verify_integrity`.
       PASS/PASS_WITH_FINDINGS allows. FAIL denies, naming the report.
     - **Report-only delta.** Run `git log -n 20 --format="%H %T" <head>` and skip
       the head itself. Take the first commit with a valid record. If the diff from
       that commit to the head is entirely exempt, apply its verdict.
     - Otherwise deny with "missing verdict".
  4. **Deny message.** Name the tree, the commit and the reason, then say:
     "Run the reviewer (pyrrho) on this exact commit — that is the remedy (or fix
     the findings and re-review). Do not route around this gate via other tools
     (gh api, web UI, MCP). Only add a `QA-Override: <reason>` line to the PR body
     if the user explicitly asked for it in this conversation — quote their words
     in the reason." Every git call has a 3 s timeout.
  5. `main()`: copy the guard. Malformed stdin and internal errors after
     positive identification exit 2.
  **Files**: `hooks/pr_qa_gate.py` (new, under 400 lines)
  **Acceptance criteria**:
  - Every TA3 row behaves as specified.
  - The prefilter-negative path makes no subprocess call.
  - ruff is green.
  **QA Scenarios**: In a scratch repo, pipe
  `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"gh pr create --fill"}}`
  into the hook.
  - Without a verdict, it prints a deny JSON.
  - After an A5 PASS, it prints nothing and exits 0.
  - `gh pr view` prints nothing and makes no git call.

- [ ] A8. [impl] Wire the gate in the installer
  **Complexity**: simple · **Placement**: subagent · **Depends**: A7
  **What to do**:
  1. Confirm two facts in the current Claude Code hooks docs, and record each
     answer in the function's docstring:
     - **(a)** whether `matcher` takes a regex;
     - **(b)** whether a documented `if` permission-rule condition (for example
       `Bash(gh *)`) exists, and how it treats compound commands.

     Use the claude-code-guide or librarian agent.
  2. Add `wire_pr_qa_gate_hook(config_dir, *, dry_run)` to `install.py`, next to
     `wire_planner_spawn_guard_hook`:
     - `PreToolUse`, `pr_qa_gate.py`;
     - matcher per D10;
     - `extra={"onFailure":"block","timeout":10}`.
     - Add an `if` condition **only** if it is documented **and** handles compound
       commands (`cd x && gh pr create`). Otherwise rely on the prefilter.
     - The docstring notes that the matcher overlaps the check-file guard on the
       shell tools.
  3. Call it at both call sites (L1006–1010 and L1068–1072).
  **Files**: `install.py`
  **Acceptance criteria**:
  - `python install.py --dry-run` lists the hook.
  - A second install is idempotent.
  - Existing install tests are green.
  - Net growth of `install.py` is under 60 lines.
  **QA Scenarios**: Install twice against a temp `HOME`. There is exactly one
  `pr_qa_gate.py` entry, and it has `onFailure: block`.

- [ ] A10. [impl] SessionStart override nudge `hooks/qa_override_nudge.py`
  **Complexity**: standard · **Placement**: subagent · **Depends**: A2
  **What to do**: Model it on `dream_nudge.py` / `memory_trigger_nudge.py`.
  1. Expose `override_nudge(event) -> str`.
     - Resolve `store_dir(event cwd)`. When it is None, return "".
     - Read `overrides.log` and the watermark `<store>/overrides.seen`, which holds
       the byte offset already surfaced.
     - If there are new entries, return a short block: "N QA override(s) logged
       since last session in <repo>", then up to 5 lines `<ts> <kind> — <reason>`,
       then "the PRs went out without a reviewer verdict — consider running the
       reviewer on them now".
     - Advance the watermark atomically.
     - A corrupt watermark is read as offset 0: the logged overrides are repeated
       once and the watermark is rewritten (user decision, 2026-12-24).
     - Never raise: any other error returns "".
  2. In `hooks/harvest_nudge.py:main`, call it next to `trigger_nudge` and
     `dream_nudge` and print a non-empty result (D13). No `install.py` change.
  3. Optional: the nudge also lists records with `unverified_blockers > 0` created
     since the watermark, in one line (D11).
  **Files**: `hooks/qa_override_nudge.py` (new, under 150 lines), `hooks/harvest_nudge.py` (+5 lines)
  **Acceptance criteria**:
  - Existing `tests/test_harvest_nudge.py` is green.
  - The nudge prints once per new override and is silent on the next session.
  **QA Scenarios**: In a scratch repo, append two override lines, then pipe a
  SessionStart event into `harvest_nudge.py`.
  - The block shows 2 entries.
  - A second run shows nothing.

- [ ] TA1. [test] Verdict store + recorder — `tests/test_qa_verdict_store.py`, `tests/test_record_qa_verdict.py`
  **Complexity**: standard · **Placement**: subagent (test-writer) · **Depends**: A2, A5
  **What to do**:
  - **`is_exempt` table:**
    - `docs/guide.md` → yes; `docs/app.tsx` → no; `docs/img/x.PNG` → yes;
    - `.sisyphus/x.py` → yes; `memory/a.json` → yes; `src/readme.md` → no.
  - **Records:** round-trip; a corrupt record reads as None.
  - **Lenient parser:**
    - a finding inside a fence is skipped;
    - confidence tags work with and without brackets;
    - `Status: Fixed (abc)` counts as Fixed;
    - a missing confidence tag raises `ReportError`.
  - **Verdicts:** the `derive_verdict` truth table, including UNVERIFIED-only
    findings producing `unverified_blockers`.
  - **Integrity and overrides:** `verify_integrity` mismatches; `append_override`
    swallows an unwritable directory.
  - **Recorder:** every A5 exit path, with these exact cases:
    - unrelated dirty noise is allowed;
    - a dirty file that overlaps the change fails;
    - a Severity Summary mismatch only warns;
    - the warning banner prints;
    - `origin/<b>` is preferred over the local ref.

- [ ] TA2. [test] Parser — `tests/test_pr_command_parse.py`
  **Complexity**: standard · **Placement**: subagent (test-writer) · **Depends**: A3
  **What to do**:
  - Pure-function fixtures for the parse rows of the TA3 matrix.
  - `is_candidate` never raises: it is fed `None`, a non-dict `tool_input`, and a
    non-string command.
  - Prefilter negatives: `gh pr view|list|merge|checks`, `cd ~/github/x && ls`,
    `git log --grep pr`.
  - `find_override` covers quotes, heredocs, and a trailing `)`/`EOF`.

- [ ] TA3. [test] Gate fixture matrix — `tests/test_pr_qa_gate.py`
  **Complexity**: standard · **Placement**: subagent (test-writer) · **Depends**: A7
  **What to do**:
  - Use temp git repos, each with a bare `origin` so that `origin/main` resolves.
  - Test `evaluate` directly. Test exit codes through `main()` in a subprocess.
  - The required rows:

  | # | Case | Expected |
  |---|---|---|
  | 1 | `grep -r "gh pr create" docs/` (mention only) | allow |
  | 2 | `git commit -m "run gh pr create later"` | allow |
  | 3 | `ls -la` with `parse` patched to raise | allow, and `parse` is never called |
  | 4 | `gh pr create`, no record | deny, "missing verdict" |
  | 5 | PASS record for the HEAD tree | allow |
  | 6 | PASS_WITH_FINDINGS record | allow |
  | 7 | FAIL record | deny, names the report |
  | 8 | Report header mismatches, or the report is missing | deny |
  | 9 | `cd <other-repo> && gh pr create` | evaluated in the other repo |
  | 10 | PowerShell `Set-Location <repo>; gh.exe pr create` | evaluated in that repo |
  | 11 | Stacked `--base feat-a` whose delta is `docs/*.md` only | allow |
  | 12 | `--head feat-b` with the record on feat-b's tree | allow; deny when only HEAD has the record |
  | 13 | Harvest shape: `gh pr create --base main` whose delta is `memory/` + `.sisyphus/` + `docs/x.md` | allow |
  | 14 | `src/readme.md` changed, no record | deny |
  | 15 | Rename `src/a.py` → `docs/a.md` | deny (D9) |
  | 16 | Report-only commit on top of a PASS-recorded commit | allow |
  | 17 | `--body "QA-Override: user said 'ship it without review'"` | allow; `overrides.log` gets one line |
  | 18 | Override reason under 15 characters | deny, "too short" |
  | 19 | Body without an override | deny |
  | 20 | `--body-file body.md` / `-F body.md` containing an override | allow |
  | 21 | Heredoc `--body "$(cat <<'EOF' … QA-Override: … EOF)"` | allow |
  | 22 | `--draft`, no record | deny |
  | 23 | cwd not in a git repo | allow, stderr note, no `overrides.log` written even when an override is present |
  | 24 | `gh api repos/o/r/pulls -f head=x -f base=main -f title=t` | gated like row 4 |
  | 25 | `gh api repos/o/r/pulls` (GET) | allow |
  | 26 | MCP `mcp__github__create_pull_request {head, base, body}` | gated; an override in `body` works |
  | 27 | Unbalanced quotes containing `gh pr create`, no record | deny; with a PASS record for HEAD, allow (D5) |
  | 28 | `--head` that resolves nowhere | deny, names the override |
  | 29 | Malformed stdin to `main()` | exit 2 |
  | 30 | `docs/app.tsx` changed, no record | deny (D12) |
  | 31 | `docs/guide.md` only | allow |
  | 32 | Heredoc body with an odd number of `"` (for example `He said "hi`) and a PASS record | allow; the same without a record → deny; with an override in the raw text → allow |
  | 33 | Body containing a markdown table (`\| a \| b \|`) and a PASS record | allow, and the head is resolved correctly |
  | 34 | Body containing backticks (`` `code` ``) and a PASS record | allow |
  | 35 | Apostrophe inside a `<<'EOF'` heredoc (`don't`) and a PASS record | allow |
  | 36 | `gh pr view 12` | allow, no git call |
  | 37 | `gh pr create --help` | allow |
  | 38 | `cd ~/github/x && ls` | allow, and `parse` is never called |

- [ ] TA4. [test] Installer wiring — `tests/test_install_pr_qa_gate.py`
  **Complexity**: simple · **Placement**: subagent (test-writer) · **Depends**: A8
  **What to do**: Use the `WireCommandHookMatcherTest` setup.
  - Assert the matcher per D10 as implemented, `onFailure`, `timeout`, and that
    `async` is absent.
  - Assert idempotence.
  - Assert that it coexists with the check-file guard.

- [ ] TA5. [test] Charter pins — `tests/test_post_build_qa_charters.py`
  **Complexity**: simple · **Placement**: subagent (test-writer) · **Depends**: A4, A6
  **What to do**:
  - **`reviewer.md`** (resolved through `_themed`):
    - passes 7 and 8, and the no-plan `N/A` rule;
    - the Commit, Tree and Verdict header, and `NONE`;
    - the recorder invocation;
    - `Re-review of:` and the `HHMM` file name.
  - **`orchestrator.md`:**
    - VERIFY order: docs, then qa-guard, then the CI commit, then Step 2;
    - the skip rule naming `QA-Override` and the user's words;
    - DELIVER using `--body-file` and no longer containing a Documentation Update
      heading.

- [ ] TA6. [test] Override nudge — `tests/test_qa_override_nudge.py`
  **Complexity**: simple · **Placement**: subagent (test-writer) · **Depends**: A10
  **What to do**: In temp repos, cover:
  - no log → "";
  - new entries → the block, capped at 5 lines;
  - the watermark advances, so the second call returns "";
  - a corrupt log → "" with no raise;
  - a corrupt watermark is read as offset 0, so the logged overrides are repeated
    once and the watermark is rewritten (user decision, 2026-12-24);
  - `harvest_nudge.main` includes the block.

- [ ] A9. [docs] Document the gate, the nudge and the limits
  **Complexity**: standard · **Placement**: subagent (doc-researcher → doc-writer)
  **What to do**:
  - **`docs_site/docs/hooks.md`:**
    - a section `## PreToolUse — pr_qa_gate.py` covering detection, the
      exemptions (D12), the override, its log and nudge, and fail-open versus
      fail-closed (D5);
    - **Limitations:** the web UI, `gh` outside tool calls or through aliases,
      CI-opened PRs, Codex and post-PR pushes. The gate is a guardrail, not a
      security control.
    - Document the SessionStart override nudge in the same file.
  - **`docs/design/tool-guards.md`:** add an entry.
  - **`README.md`:** update L198, and add the re-run of `python install.py`.
  - **`AGENTS.md`:** update L11.
  - **`docs_site/docs/outside-claude-code.md`** and **`harnesses/codex/README.md`:**
    state that Codex is not gated.
  - **`docs_site/gen_lifecycle.py`:** update the VERIFY and DELIVER entries in
    `PHASE_PROSE`, keeping the line count net-zero.
  **Acceptance criteria**:
  - All `docs_site` tests are green.
  - `wc -l docs_site/gen_lifecycle.py` is unchanged.
  - No bare `#N`.

---

## TODOs — PR B: UI auditor `zeuxis` (`ui-auditor`, provisional)
Placement for the whole PR: **spawn**, on a new branch from `main` after PR A merges.

- [ ] B2. [impl] Charter `agents/ui-auditor.md`. **Checkpoint**: CI is green only after B3.
  **Complexity**: standard · **Placement**: subagent
  **What to do**:
  1. **Frontmatter:**
     - `name: ui-auditor`;
     - a description of at least 40 characters, ending "Distinct from `reviewer`
       (code audit), `qa-guard` (CI checks) and `vision` (media extraction).";
     - `model: claude-opus-5-5`, `effort: medium`;
     - `tools: Read, Write, Bash, Grep, Glob`. No Edit, no MCP and no Figma tools.
  2. **Boundaries.**
     - A `Hard file boundary:` sentence that names the "report".
     - The `Hard shell boundary:` paragraph from `reviewer.md` L21–29, with
       carve-outs as separate sentences:
       - the Playwright browser cache;
       - the dev server's own build caches;
       - the screenshot store `<git-common-dir>/nescio-qa/ui/<date>-<topic>/`;
       - its own `mktemp -d`.
  3. **Required inputs.** If any is missing, return `BLOCKED` and name it:
     - the dev-server command and a free, dedicated port;
     - auth: a test account, or a storageState file;
     - seed data;
     - viewports: the design widths plus one mobile width;
     - theme and locale;
     - design sources: `.sisyphus/design/<name>.md` and/or image files, each with
       width and DPR.
  4. **Privacy.**
     - **Synthetic seed data only.** If told to use a production or staging copy
       containing real users, return `BLOCKED`.
     - **Credentials stay outside the repo and the store.** The storageState and
       test credentials live outside both. They are never copied into the store,
       the screenshots or the report. Never print them.
     - **Store-relative links only.** Report links are relative to the store root
       (`ui/<date>-<topic>/<file>.png`), never absolute user paths. The report
       states the store root once, as `<git-common-dir>/nescio-qa/`.
     - **30-day retention.** On each run, prune its own store entries older than 30
       days, deleting each by the exact path it lists. Never use a glob.
  5. **Setup.**
     - Never run `npm install` in the product repo. Missing dependencies mean
       `BLOCKED`.
     - Install `playwright`, `pixelmatch` and `pngjs` into its own `mktemp -d`.
     - Check the Playwright version before using newer APIs (ariaSnapshot `boxes`
       needs v1.60 or later).
     - Confirm the served build comes from this worktree.
     - Record the dev server's PID, and kill only its own process tree:
       `taskkill /T /PID` on Windows, the process group elsewhere.
  6. **Mode 1, Playtest.**
     - Walk the flows named in the plan.
     - Capture console errors, `pageerror`, `requestfailed` and responses with
       status 400 or above.
     - Check keyboard reachability and focus, and the empty, loading and error
       states.
     - Take an ariaSnapshot of the page structure.
  7. **Mode 2, Design fidelity: measure first.**
     - Compare computed styles (colour, font, size, weight, line height, spacing,
       radius) against design values and tokens.
     - Compare element boxes against the design geometry.
     - Capture screenshots with a fixed viewport and `deviceScaleFactor`,
       `animations:'disabled'`, after `document.fonts.ready`, with dynamic regions
       masked.
     - Run pixelmatch (threshold 0.1) on same-size images only. Crop or pad, never
       stretch, and report any size mismatch. The diff ratio is triage, not a
       verdict.
     - Use model judgment only for coarse layout and hierarchy.
     - With no design values (images only), label findings `approximate`.
  8. **Report** at `docs/reports/YYYY-MM-DD-ui-<topic>.md`.
     - Use the reviewer header shape: Commit, Tree, Verdict, derived by the same
       rules.
     - Use the same severity and confidence scheme.
     - Do **not** run the recorder.
  Target: under 260 lines.
  **Files**: `agents/ui-auditor.md` (new)
  **Acceptance criteria**:
  - The frontmatter follows the conventions.
  - `test_claude_md_model_ids` is green.
  - The omit-CLAUDE.md key is not set.
  - The roster tests are expected red until B3 lands.

- [ ] B3. [impl] Register the agent across the roster (completes the B2 checkpoint)
  **Complexity**: simple · **Placement**: subagent · **Depends**: B2
  **What to do**: Mechanical; follow the existing entries.
  - **Roster entries** in `scripts/_crew_common.py`:
    - `PAIRS`: add `("ui-auditor","zeuxis")`.
    - `PAIR_RATIONALE["ui-auditor"]`: "the painter whose grapes fooled the birds —
      judged by whether the rendering matches the real thing".
    - `WRITE_BOUNDED`: add `"ui-auditor"`.
    - `BOUNDARY_SCOPE_TERMS["ui-auditor"] = inclusion("report")`.
    - `SHELL_BOUNDED`: add `"ui-auditor"`.
    - Update the `renamed_agents` docstring count from eleven to twelve.
  - **Pinned literals in tests:**
    - the `WRITE_BOUNDED` pin in `tests/test_agent_definitions.py`;
    - the PAIRS literal in `tests/test_apply_theme.py:ThemeNamePinTest`.
  - **Codex:** in `harnesses/codex/mapping.toml`, add to `[exclude]`:
    `ui-auditor = "Not in the v1 subset: dispatched only from the orchestrator's VERIFY phase, which Codex does not have."`
  - **Catalog and diagram:**
    - Add the agent to the VERIFY bucket of both
      `docs_site/catalog_groups.AGENT_GROUPS` and `brand/make_diagrams.CREW_GROUPS`,
      between `qa-guard` and `reviewer`.
    - Re-run `python brand/make_diagrams.py`.
    - Copy the tokenised SVG to `docs_site/docs/assets/diagrams/diagram-crew.svg`,
      as `CrewRosterTest` describes.
  - **PR body:** add the `Module-check:` line from the over-tripwire table.
  **Acceptance criteria**:
  - All four unittest roots, ruff and `gen_codex_agents.py --check` are green.
  - In a `mktemp -d` copy, `apply_theme.py` round-trips `zeuxis.md` in both
    directions.

- [ ] B4. [impl] Orchestrator VERIFY Step 2a — UI gate
  **Complexity**: standard · **Placement**: subagent · **Depends**: B2 (interface only)
  **What to do** in `agents/orchestrator.md`, between Step 1 (after the CI commit)
  and Step 2. About 15–20 lines, shaped like the librarian gate at L82–93:
  1. Ask: "Did this change touch user-facing UI in a repo with a runnable front
     end?" If not, skip it in one line.
  2. If yes, assemble the B2 inputs. Ask the user for any that are missing before
     dispatch.
     - **Figma link:** call `get_design_context` + `get_variable_defs` once, and
       save the values to `.sisyphus/design/<name>.md`.
     - **Pasted images:** ask for file paths plus width and DPR (D6).
     - **Seed data:** state that it must be synthetic.
  3. Dispatch `ui-auditor`. Critical/Major findings become builder fix tasks, then
     re-run it before Step 2.
  4. Add one line to DISCOVER: record the design sources and UI-run inputs for
     UI-facing tasks.
  Net growth: under 30 lines.
  **Acceptance criteria**:
  - `TestOrchestratorWiring` and the `docs_site` tests are green.
  - Step 2a sits between Step 1 and Step 2.

- [ ] B5. [test] UI auditor + roster collision guard — `tests/test_ui_auditor_charter.py`, `tests/test_roster_name_collisions.py`
  **Complexity**: standard · **Placement**: subagent (test-writer) · **Depends**: B3, B4
  **What to do**:
  - **Charter pins:**
    - the exact tools, with no `mcp__` or Figma tools; the model and effort;
    - each required input, and `BLOCKED`;
    - "never" with `npm install`; the process-tree kill; `mktemp -d`;
    - the store path;
    - the privacy rules: synthetic seed data, 30-day pruning by exact path,
      store-relative links, credentials kept out of the report and the store;
    - the `approximate` label and the same-size rule.
  - **Orchestrator pins:** Step 2a's position, and the `.sisyphus/design/` capture.
  - **Collision guard:** no functional roster name may contain another as a
    `\b`-delimited token, except `TIERED_AGENTS`. Prove that the test fails for a
    local list containing `ui-reviewer`.

- [ ] B6. [docs] Document zeuxis
  **Complexity**: simple · **Placement**: subagent (doc-researcher → doc-writer)
  **What to do**:
  - **`README.md`:**
    - the agent table (L106–114) and the theme table (L165–171);
    - the boundary prose (L124–128) and the Codex note (L202–203).
  - **`docs_site` agent and lifecycle prose:** mention the VERIFY UI audit, with a
    net-zero line count in `gen_lifecycle.py`.
  - **Policies and scope-outs to state:**
    - the Figma read-quota fallback;
    - the privacy rules;
    - no Figma tools, no hook requirement, no capture helper.
  **Acceptance criteria**:
  - The `docs_site` tests are green.
  - No bare `#N`.

---

## Success Criteria
- **PR A merged and installed** (`python install.py` re-run):
  - In any repo, `gh pr create` without a verdict is denied, and the message points
    to the reviewer.
  - After the reviewer records PASS or PASS_WITH_FINDINGS, the command goes
    through.
  - A delta of docs prose, memory or plans goes through.
  - `QA-Override: <15 or more chars>` goes through and is logged.
  - The next session start in that repo surfaces the override.
- **No unrelated calls blocked.** No unrelated Bash or PowerShell call is ever
  blocked: TA3 rows 1–3, 23 and 36–38 pass, and there are no spurious denies in a
  day of normal use.
- **Reviewer reports** carry the Plan Conformance and Performance sections and the
  Commit/Tree/Verdict header.
- **VERIFY** leaves a clean, committed tree before the reviewer runs.
- **PR B:**
  - zeuxis appears under both themes, in the catalog, in the diagram and in the
    README.
  - It is dispatched only for UI work with every input supplied.
  - **Live smoke:**
    1. In a `mktemp -d`, serve a two-element static page with
       `python -m http.server <port>`, plus a reference PNG with a different button
       colour.
    2. zeuxis reports the colour mismatch from the computed style.
    3. Afterwards no process is left running, no file exists outside the scratch
       dir and the store, and the report links are store-relative.
- **CI** is green on both PRs.
- **PR bodies:** PR B carries the `_crew_common.py` `Module-check:` line. Neither
  PR has a bare `#N` or a `Refs #N`.
