# QA Audit Report: Post-build QA, PR A (second re-review: parsed `--body` overrides and unknown-cwd tracking)

**Date:** 2026-12-25
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-24-1614-post-build-qa-gate-rereview.md`. Commits `6722122..9eb8131` on `claude/qa-agent-playtesting-design-7929b2`: dedc87f (tests), 5a7b848 (fix), 6b099f9 (docs and plan), 9eb8131 (bare `cd`). Also covers every finding in the prior report. Checked against `.sisyphus/plans/post-build-qa.md` and the user decisions in the discovery brief, including this wave's confirmed decisions on parsed `--body` overrides and an unknown cwd.
**Commit:** 9eb8131860cd9c4e4b4004d1b6f73c5ce36a739e
**Tree:** de497d24d3d73446c0cc3d7190172ef212d52758
**Verdict:** PASS_WITH_FINDINGS — three Minor findings, no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 3 Minor | 3 Info

## Executive Summary

The wave fixes most of what it set out to fix:
- A single-line inline `--body "QA-Override: ok" --title …` now denies as too short.
- `cd "$VAR"`, `cd -`, a bare `cd` and an untracked `popd` now make the cwd unknown, and the gate denies.
- `pushd`/`popd` is tracked as a stack and restored across `( … )` scopes.
- The `UNKNOWN_CWD` sentinel never reaches git or the overrides log.
- Plan A2 is amended, and the pipe-to-shell form is listed in the Known gaps.

The 159 tests in the three gate suites pass, and ruff is clean.

Three edges are left:
- **The padding bug survives in multi-line bodies.** The raw-command search still reads every line that starts with `QA-Override:`, so a multi-line `--body "…\nQA-Override: yes" --base main` still pads a 3-character reason past the 15-character floor. The same search lets a multi-line inline override through `bash -c` allow, against this wave's user decision.
- **PowerShell computed targets give a real but wrong directory.** The cwd tracker reads `Set-Location (Join-Path …)`, `(cd repo)` and `Push-Location -StackName s repo` as "stayed put", and a non-repo session cwd then allows.
- **Some bash shapes give a real but wrong directory too.** The tracker misreads `env -C dir`, a glob `cd rep*`, `cd ~-` and `pushd -n` in the same way, and a non-repo session cwd allows.

## Findings

### [MINOR] A multi-line inline `--body` still pads a short override reason with the flags after it

**Category:** Bug
**File(s):** `hooks/pr_qa_gate.py:82`, `hooks/pr_command_parse.py:62`, `hooks/pr_command_parse.py:136`, `docs_site/docs/hooks.md:191-193`
**Confidence:** [VERIFIED]
**Status:** Open. This is the prior report's first finding. It is fixed for a single-line `--body` value and still open when the override sits on a later line of a multi-line value.

**Description:**
5a7b848 added `body_text`, the parsed `--body` value, and dropped the `--body`/`-b` alternative from `_OVERRIDE`. But `_override` still runs `find_override` on the raw command first. It does this so heredoc bodies keep working, because the parser blanks them before tokenising. `_OVERRIDE` is now `^ {0,3}QA-Override:…([^\r\n]*)` per physical line. In a double-quoted `--body` that spans lines, the override line is a raw line that starts with the marker, and it runs on to the closing quote and every flag after it. `_OVERRIDE_TAIL` strips only trailing quotes and whitespace. The raw match comes first in `found`, so the padded reason wins. When the parsed `body_text` reason is valid, the padded raw reason is still the one that gets logged.

The same raw search reads any multi-line quoted argument in the command, so it has two more effects:
- **`bash -c` and `xargs`.** A multi-line inline override inside `bash -c '…'` or `xargs …` allows. This wave's user decision says an inline override through `xargs` / `bash -c` denies; only the single-line form now does.
- **`git commit -m`.** A `QA-Override:` line in a commit message, `git commit -m "…\nQA-Override: …" && gh pr create`, counts as the PR's override.

**Evidence:**
At 9eb8131:
- `hooks/pr_qa_gate.py:82`: `found = [r for r in (find_override(raw), find_override(req.body_text),`
- `hooks/pr_command_parse.py:62`: `_OVERRIDE = re.compile(r"^ {0,3}QA-Override:[ \t]*([^\r\n]*)")`
- `hooks/pr_command_parse.py:136`: `return _OVERRIDE_TAIL.sub("", m.group(1)).strip()`
- `docs_site/docs/hooks.md:191-193`: ``An inline`` / ``--body "QA-Override: …"` is read from the parsed argument, so flags after`` / ``it (`--title "…"`) never become part of the reason``

I ran these through the hook process (`python hooks/pr_qa_gate.py`) in a scratch repo with no record (`\n` is a real newline):
```
'gh pr create --title "Fix" --body "## Summary\n\nDone.\n\nQA-Override: yes" --base main'
    body_text reason 'yes' (short) | raw reason 'yes" --base main'            gate: ALLOW
'gh pr create --body "Summary\nQA-Override: ok" --title "Fix the parser bug"'
    raw reason 'ok" --title "Fix the parser bug'                               gate: ALLOW
"bash -c 'gh pr create --body \"x\nQA-Override: user said skip it ok\"'"   gate: ALLOW
"bash -c 'gh pr create --body \"QA-Override: user said skip it ok\"'"      gate: DENY  (single line: as decided)
'git commit -m "msg\n\nQA-Override: commit trailer text here" && gh pr create --fill'
    raw reason 'commit trailer text here" && gh pr create --fill'              gate: ALLOW
```
`test_override_on_its_own_line_inside_a_multiline_body_allows` (`tests/test_pr_qa_gate_cwd_and_inline_override.py:91-94`) puts `--body` last, so it does not catch the trailing-flag case.

**Impact:**
The 15-character floor again depends on whether the body is on one line. Agents often write a multi-line `--body "## Summary …"` followed by `--base`. On that shape a reason like `yes` passes and the log records flag text. This is still a guardrail weakness, not a bypass of intent, because the literal marker has to be written. But the docs and this wave's user decision both say otherwise.

**Reproduction Steps:**
1. In a repo with no record, pipe `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"gh pr create --title \"Fix\" --body \"Summary\n\nQA-Override: yes\" --base main"}}` (real newlines) into `python hooks/pr_qa_gate.py`.
2. Expected: deny, "reason is too short (3 chars)". Actual: allow, and `overrides.log` gets `"reason": "yes\" --base main"`.

**Recommended Fix:**
Search only the heredoc bodies in the raw text, not the whole command:
- have `strip_heredocs` (or a sibling) return the blanked bodies;
- run `find_override` on those bodies instead of on `raw`.

This keeps the heredoc case, removes the padding, and makes `bash -c` / `xargs` deny as decided. It also stops a commit message counting as the PR's override. Then add the first and third commands above to `InlineBodyOverrideTest`.

---

### [MINOR] PowerShell `Set-Location (…)`, `(cd x)` and `-StackName` give a real but wrong cwd, and a non-repo session cwd allows

**Category:** Bug
**File(s):** `hooks/shell_text.py:195-207`, `hooks/pr_command_parse.py:175-177`, `hooks/pr_qa_gate.py:213-216`
**Confidence:** [VERIFIED]
**Status:** New. The tracker code predates the range. This wave's "a directory the command text does not reveal fails closed" contract does not cover these forms.

**Description:**
`_resolve` takes the first argument that does not start with `-` as the target. It checks only that word for `$` and backticks. In PowerShell, `Set-Location (Join-Path $PWD 'repo')` tokenises to the target `(Join-Path`. That word has no `$` (the variable is a later word), and it is not a directory, so the tracker returns `(cwd, False)`: "the cd failed, stay put". `mark_scopes` runs only for bash, so a PowerShell `(cd repo)` segment has the command word `(cd`, which is not a cd name, and it is not tracked at all. In PowerShell, `( … )` grouping does change the runspace location. `Push-Location -StackName s repo` takes `s` as the target. A bare `Push-Location` is read as bash's swap, but in PowerShell it pushes and stays. In each case the gate checks a directory the command does not run in. If that directory is not a repository, `_check` reaches the "not in a git repo; not gating this PR" branch and allows.

**Evidence:**
At 9eb8131:
- `hooks/shell_text.py:198`: `if a == "-" or not a.startswith("-"):`
- `hooks/shell_text.py:206`: ``if target == "-" or "$" in target or "`" in target:``
- `hooks/shell_text.py:218`: `return (new, True) if os.path.isdir(new) else (cwd, False)`
- `hooks/pr_command_parse.py:175`: `if not powershell:`
- `hooks/pr_command_parse.py:176`: `text = mark_scopes(text)`
- `hooks/pr_qa_gate.py:214`: `print(f"pr_qa_gate: {req.cwd} is not in a git repo; not gating this PR",`

I ran these through the hook in a scratch layout: `parent/` (not a repo) contains `parent/repo` (a repo with no record). Session cwd: `parent`.
```
PowerShell  "Set-Location (Join-Path $PWD 'repo'); gh pr create --fill"   parsed cwd parent -> ALLOW
PowerShell  "cd (Resolve-Path repo); gh pr create --fill"                  parsed cwd parent -> ALLOW
PowerShell  "(cd repo); gh pr create --fill"                               parsed cwd parent -> ALLOW
PowerShell  "Push-Location -StackName s repo; gh pr create --fill"         parsed cwd parent -> ALLOW
PowerShell  "Push-Location repo; Push-Location; gh pr create --fill"       parsed cwd parent -> ALLOW
PowerShell  "cd repo; gh pr create --fill"                                 control           -> DENY
```
Real `pwsh` 7, run from `parent`, ends in `parent\repo` for all of the first five shapes. The gh call runs in the repo.

**Impact:**
In PowerShell, a PR opens with no verdict when the session cwd is a non-repo parent and the agent moves into the repo with a computed path. `Set-Location (Join-Path …)` is an ordinary PowerShell idiom. This is the same fail-open class as the prior report's second finding, reached through PowerShell syntax that the `$`/backtick check does not see.

**Reproduction Steps:**
1. Create `parent/` (not a repo) containing `parent/repo` (a repo with no record).
2. Pipe `{"tool_name":"PowerShell","cwd":"<parent>","tool_input":{"command":"Set-Location (Join-Path $PWD 'repo'); gh pr create --fill"}}` into the hook.
3. Expected: deny (unknown cwd, or missing verdict). Actual: allow, with the "not in a git repo" note.

**Recommended Fix:**
- In PowerShell, make the cwd unknown when the target starts with `(` or `@(`, or when any argument holds `$`.
- Treat a segment whose first word starts with `(` and contains a cd name as unknown.
- Make `Push-Location -StackName` and a bare `Push-Location` unknown, or model them: bare pushes and stays.
- See the shared fix under the next finding.

---

### [MINOR] Bash `env -C`, glob targets, `cd ~-` and `pushd -n` give a real but wrong cwd, and a non-repo cwd allows

**Category:** Bug
**File(s):** `hooks/shell_text.py:37`, `hooks/shell_text.py:208`, `hooks/shell_text.py:218`, `hooks/shell_text.py:237-246`
**Confidence:** [VERIFIED]
**Status:** New. The code predates the range. The brief asked specifically whether any shape still yields a real but wrong path.

**Description:**
Four bash shapes change the directory in a way the tracker does not model:
- **`env -C dir` / `env --chdir=dir`.** `command_word` knows `-C` takes a value, so it skips the value correctly. But nothing applies the directory, so gh is evaluated in the old cwd.
- **A glob target (`cd rep*`, `cd re?o`).** The pattern is joined literally and is not a directory. The tracker reads it as a failed `cd` and stays put, while the shell expands the glob and moves.
- **`cd ~-` (`$OLDPWD`).** `expanduser` leaves `~-` unchanged, so the tracker again stays put.
- **`pushd -n dir`.** `-n` adds to the stack without changing directory. The tracker skips the flag and moves into `dir`.

Two more shapes are listed as Known gaps or are contrived, so they are not counted here:
- `cd x | …` and `cd x & …` are documented.
- A conditional `false && cd ../other; gh pr create` follows a `cd` that never ran.

**Evidence:**
At 9eb8131:
- `hooks/shell_text.py:37`: `"env": frozenset({"-u", "--unset", "-C", "--chdir", "-S"}),`
- `hooks/shell_text.py:208`: `target = os.path.expanduser(target)`
- `hooks/shell_text.py:218`: `return (new, True) if os.path.isdir(new) else (cwd, False)`
- `hooks/shell_text.py:237`: `if any(_STACK_ARG.match(a) for a in args):  # \`pushd +1\` rotates the stack`
- `hooks/shell_text.py:243`: `new, moved = _resolve(cwd, event_cwd, args, powershell)`

Hook runs in the same scratch layout:
```
cwd=parent       'env -C <parent>/repo gh pr create --fill'       parsed cwd parent -> ALLOW
cwd=parent       'env --chdir=<parent>/repo gh pr create --fill'  parsed cwd parent -> ALLOW
cwd=parent       'cd rep* && gh pr create --fill'                 parsed cwd parent -> ALLOW
cwd=parent       'cd ~- && gh pr create --fill'                   parsed cwd parent -> ALLOW
cwd=parent/repo  'pushd -n ../other; gh pr create --fill'         parsed cwd other  -> ALLOW
```
Real Git Bash from `parent`: `cd rep* && pwd` and `env -C repo pwd` both print `…/parent/repo`, and `pushd -n ../parent/other; pwd` stays in `parent`.

**Impact:**
This is the same fail-open class as the previous finding. Each shape is less common than `cd "$VAR"`, which is why the finding is Minor.

**Reproduction Steps:**
1. Use the layout above. Pipe `{"tool_name":"Bash","cwd":"<parent>","tool_input":{"command":"cd rep* && gh pr create --fill"}}` into the hook.
2. Expected: deny. Actual: allow ("not in a git repo").

**Recommended Fix:**
Point fixes:
- Make a target that contains `*`, `?` or `[`, or that starts with `~-` or `~+`, unknown.
- Apply `env -C` / `--chdir` (and `sudo -D`) as a `cd` for the gh segment.
- Make `pushd -n` keep the cwd.

The root-cause fix, which also covers the previous finding: the "not a git repository" branch is the only fail-open sink. Allow there only when the command contains no directory-changing word (`cd`, `pushd`, `popd`, `chdir`, `sl`, `Set-Location`, `Push-Location`, `Pop-Location`, `env -C` / `--chdir`). Otherwise deny with the existing "could not tell which repository" reason. The cost is a false deny only for PR commands run outside any repository after a `cd`. gh usually fails on those anyway.

---

### [INFO] A relative `--body-file` under an unknown cwd is read against the sentinel, so its override is not seen

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:258`, `hooks/pr_command_parse.py:313`, `hooks/shell_text.py:57-58`, `docs_site/docs/hooks.md:239-240`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_gh_pr_create` passes the tracked cwd to `_read_body_file`, which joins it with the path. When the cwd is `UNKNOWN_CWD`, that path is `"\x01UNKNOWN_CWD/b.md"`. The open fails, the body is `None`, and the override in the file is not found. The gate then denies for an unknown cwd. This fails closed, so it is safe. But it contradicts two things:
- the docs ("A valid `QA-Override:` still allows");
- the sentinel's own comment ("callers must check for it before handing a cwd to git or the filesystem").

An absolute `--body-file` works.

**Evidence:**
- `hooks/pr_command_parse.py:258`: `full = os.path.join(cwd, native_path(os.path.expanduser(path)))`
- `hooks/shell_text.py:57-58`: ``# the text (`cd "$VAR"`, `cd -`, an untracked `popd`). Never a real path: callers must`` / `# check for it before handing a cwd to git or the filesystem.`
- Probe: `cd "$X" && gh pr create --body-file b.md` (b.md holds a valid override) → DENY "could not tell which repository"; the same command with an absolute path → ALLOW, unlogged.

**Impact:**
The user gets a false deny. Nothing leaks: on Windows `\x01` is not a legal path character, and on POSIX the relative path would have to exist under the hook's own cwd.

**Recommended Fix:**
Skip a relative body-file read when `cwd == UNKNOWN_CWD`. Say in the docs that a relative `--body-file` is not read after an unknowable `cd`.

---

### [INFO] Small leftovers in the new tracker code

**Category:** Maintainability
**File(s):** `hooks/shell_text.py:189`, `hooks/pr_qa_gate.py:195-198`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
- **A dead parameter.** `_resolve` no longer uses `event_cwd`: its only reader was the removed `return event_cwd`. `chdir`, `track_dir` and `_scan` still thread it through. `hooks/shell_text.py:189`: `def _resolve(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> tuple[str, bool]:`
- **A stale deny message.** The unknown-cwd deny names "a variable, `cd -` or a `popd`". It omits the bare `cd` that 9eb8131 added, and `pushd +N`. `hooks/pr_qa_gate.py:196`: ``"directory comes from a variable, `cd -` or a `popd` the gate "``

**Recommended Fix:**
Drop the `event_cwd` parameter, and add "a bare `cd`" to the message.

---

### [INFO] The prior report's INFO items are still open

**Category:** Maintainability / Performance
**File(s):** `hooks/pr_qa_gate.py:36-38`, `hooks/pr_qa_gate.py:188`, `scripts/record_qa_verdict.py:105`, `.sisyphus/plans/post-build-qa.md:585`
**Confidence:** [VERIFIED]
**Status:** Open (not in this wave's scope)

**Description:**
None of these was in scope for this wave, and all are unchanged:
- **Eager imports.** `hooks/pr_qa_gate.py:36`: `from pr_command_parse import ParseError, PrRequest, find_override, is_candidate, parse`
- **A short override denies before the verdict is read.** `hooks/pr_qa_gate.py:188`: `if short is not None and not reason:`
- **The D11 one-line nudge.** `.sisyphus/plans/post-build-qa.md:585`: `since the watermark, in one line (D11).`
- **Private store helpers.** `hooks/pr_qa_gate.py:38`: `_git, _rev, append_override, default_base, is_exempt, read_record, resolve_ref,` and `scripts/record_qa_verdict.py:105`: `m = _SUMMARY_RE.search("\n".join(store._visible_lines(text)))`

**Recommended Fix:**
The same as in the prior reports.

---

## Prior Findings Status

| Prior finding | Status | Evidence at 9eb8131 |
|---|---|---|
| [MINOR] Inline `--body` reason runs to end of raw line; inline-code example counts | **Fixed** for single-line values and the mid-line inline-code case; **Open** for multi-line values (first finding) | `pr_command_parse.py:62` line-anchored only; `:311-312` `elif name in ("--body", "-b"):` / `body = val`. Probes: all four prior commands now deny (`too short` ×3, missing verdict for the inline-code body) |
| [MINOR] `cd "$VAR"` and `popd` send the gate to the wrong directory | **Fixed** for the named forms. Related shapes are still open (second and third findings) | `shell_text.py:206` → `UNKNOWN_CWD`; `:231-234` popd stack; `pr_qa_gate.py:190` `if req.cwd == UNKNOWN_CWD:`. Probes: `cd "$PWD/repo"`, `cd -`, bare `cd`, `popd`, `Pop-Location` from a non-repo → DENY "could not tell which repository" |
| [MINOR] `qa_verdict_store.py` 404 lines vs A2 "under 350" | **Fixed** (plan amended) | `.sisyphus/plans/post-build-qa.md:282-287` `amended 2026-12-25: 404 lines in the build …` |
| [INFO] `echo … \| bash` not detected or documented | **Fixed** (documented as a Known gap) | `docs_site/docs/hooks.md:260-261` ``Text piped into a shell is not detected: `echo "gh pr create" \| bash` and`` |
| [INFO] Eager imports; short override before verdict; D11 nudge; private helpers | Open | last INFO |

The prior report had no Critical or Major findings.

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| A2 | Store line criterion | Met (amended) | plan `:282-287`; `wc -l` 404 |
| A3 | Parser and helpers under 400 lines; `shell_write_targets.py` unchanged | Met | `pr_command_parse.py` 352, `shell_text.py` 257; `shell_write_targets.py` not in `git diff --stat 6722122..HEAD` |
| A3 | Prefilter one regex, never raises | Met (unchanged) | `pr_command_parse.py:102-110` |
| A7 / D5 | Fail closed after positive identification; a valid override with an unresolvable environment allows unlogged | Met for an unknown cwd; Partial for wrongly tracked cwds (second and third findings) | `pr_qa_gate.py:190-198` |
| User decision (this wave) | Inline `--body` override read only from the parsed value; inline override via `xargs`/`bash -c` denies | Partial | single-line: `test_backstop_request_does_not_read_an_inline_body_override` passes; a multi-line one still allows (first finding) |
| User decision (this wave) | `$VAR`/backtick/`$(` targets, `cd -`, bare `cd`, untracked `popd`/`Pop-Location` → unknown → deny | Met for the listed forms | `shell_text.py:203-207`, `:231-234`; `UnknownCwdTest`, `PushdPopdTest` |
| User decision (this wave) | pushd/popd tracked as a stack | Met | `shell_text.py:227-247`; `pr_command_parse.py:189`, `:193` saves and restores `(cwd, stack)` per scope. Probes: `pushd ../other && (popd && gh …)` → evaluates the repo; `pushd repo; (pushd ../other); gh …` → evaluates `repo` |
| User decision (this wave) | Valid override + unknown cwd allows unlogged | Met (bar a relative `--body-file`, fourth finding) | `pr_qa_gate.py:191-194`; probe: stderr `override allowed but not logged`, no log line |
| A9 | Docs cover the new forms, Known gaps | Met, apart from the multi-line claim (first finding) | `docs_site/docs/hooks.md:186-197`, `:226-241`, `:255-268` |
| User decisions (earlier) | FAIL blocks; drafts gated; indented-code overrides ignored | Met (unchanged) | `pr_qa_gate.py:133`; probe `--body "    QA-Override: …"` → no override |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Sentinel never reaches git or the overrides log | Pass | `_check` returns at `pr_qa_gate.py:190-198` before `locate_store` / `_log_override`. `\x01` is stripped from the command (`pr_command_parse.py:174`), so text cannot forge it. The one filesystem use is the fourth finding (harmless) |
| An absolute `cd` re-resolves an unknown cwd; a relative one does not | Pass | `shell_text.py:211-214`; `LiteralCdStillTrackedTest` |
| `body_text` cannot yield an override the user did not write | Pass | Mid-line, backtick, fenced, indented, `--title` and placeholder forms do not count. `-db` (combined short flags) is not parsed and fails safe. `$(printf '%s\n' …)` is not read and fails safe. The raw-command search is the only source of surprises (first finding) |
| pushd/popd across `( … )`, `&&`, `;` | Pass | Scope copies the stack; `(popd)` does not affect the parent; `(pushd x)` does not leak. `\|` and `&` are documented Known gaps |
| Heredoc override still counts | Pass | `test_heredoc_body_override_still_counts` |
| Hooks-sibling module identity (memory `hooks-siblings-are-two-module-objects.md`) | Pass | The new tests import the gate as in the existing fixtures; no new patch targets on `shell_text` |
| Gate test suites | Pass | `test_pr_qa_gate_cwd_and_inline_override`, `test_pr_command_parse`, `test_pr_qa_gate_hardening`: 159 tests OK. `ruff check` on the three touched hooks: clean |

## Recommendations

1. Restrict the raw-command override search to heredoc bodies (first finding). It is one small change that closes the padding gap, the `bash -c` decision gap and the commit-message case.
2. Make "not a git repository" allow only when the command has no directory-changing word. This closes the second and third findings as a class. Then add the point fixes (PowerShell `(…)` targets, globs, `~-`, `env -C`, `pushd -n`) if the false-deny cost of the class fix is unwelcome.
3. Skip a relative `--body-file` under an unknown cwd, and update the docs (fourth finding).
4. Drop the dead `event_cwd` parameter, and add a bare `cd` to the deny message.

## Files Reviewed

- `hooks/shell_text.py`, `hooks/pr_command_parse.py`, `hooks/pr_qa_gate.py` (full, at 9eb8131)
- `git diff 6722122..9eb8131` for all eight touched files
- `tests/test_pr_qa_gate_cwd_and_inline_override.py`, test diffs in `tests/test_pr_command_parse.py` and `tests/test_pr_qa_gate_hardening.py`
- `docs_site/docs/hooks.md:180-268`, `.sisyphus/plans/post-build-qa.md` (A2 amendment, D11 lines)
- `docs/reports/2026-12-24-1614-post-build-qa-gate-rereview.md` (prior report), `agents/reviewer.md` (worktree charter)
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`, `hooks-siblings-are-two-module-objects.md`
- Live probes: about 40 commands through `hooks/pr_qa_gate.py` in a `mktemp -d` scratch layout under `%LOCALAPPDATA%\Temp`, plus real Git Bash and `pwsh` 7 runs to confirm what each shell actually does
