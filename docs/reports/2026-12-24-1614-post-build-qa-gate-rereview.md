# QA Audit Report: Post-build QA, PR A (re-review of gate hardening and the `shell_text` split)

**Date:** 2026-12-24
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-24-0121-post-build-qa-gate.md`. Commits `921e24e..9f64ce8` on `claude/qa-agent-playtesting-design-7929b2` (bfbb4ac, d1f5fc9, 1dd45e9, a2ade17, 9662171, 8500525, 86ef9d8, 79423e9, 244b72f, 9f64ce8), plus every finding in the prior report. Checked against `.sisyphus/plans/post-build-qa.md` and the user decisions in the discovery brief.
**Commit:** 9f64ce8d2912b3679f9c498c41d6bbb0125f9b5a
**Tree:** 6847e61854525dbefc13e66def285f3225642248
**Verdict:** PASS_WITH_FINDINGS — three Minor findings, no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 3 Minor | 2 Info

## Executive Summary

The hardening fixes work. All four new Minor findings from the prior report are fixed, and so is the fifth (the already-logged bypasses), apart from `gh api graphql`, which is still a documented limitation. I re-ran every probe from the prior report and each one now detects the PR or denies as it should. The `shell_text.py` split is a verified pure move: an AST comparison of all 23 moved definitions matched after the renames, no stale private names remain anywhere in the tree, and the hook imports and runs from an installed-layout `~/.claude/hooks` copy. The 377 gate-related tests pass and ruff is clean.

What is left sits at the edges:
- the inline `--body "QA-Override: …"` form takes the rest of the raw line as the reason, so flags after it pad a 2-character reason past the 15-character floor;
- the cwd tracker falls back to the session cwd for `cd "$VAR"` and ignores `popd`, so a non-repo session cwd still lets a PR through, even though the docs now say `cd` is tracked;
- `qa_verdict_store.py` has grown past the plan's 350-line criterion.

## Findings

### [MINOR] The inline `--body` override reason runs to the end of the raw line, so trailing flags defeat the 15-character floor

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:57-60`, `hooks/pr_command_parse.py:131`, `hooks/pr_qa_gate.py:84`, `docs_site/docs/hooks.md:186-189`
**Confidence:** [VERIFIED]
**Status:** New. The capture-to-end-of-line behaviour predates the range. d1f5fc9 kept it when it added the inline alternative, and the prior report's fourth finding only covered its prose half.

**Description:**
`_OVERRIDE` accepts the marker at the start of a line or right after `--body` / `-b`. In both cases it captures `[^\r\n]*`, the rest of the physical line. For a line-start override in a body file that is correct. For the inline form it is the rest of the *shell command line*. `_OVERRIDE_TAIL` strips only trailing whitespace, quotes, `)` and `EOF`, so the closing quote of the `--body` value and every flag after it stay in the reason. A reason as short as `ok`, written before `--title …`, then passes `MIN_REASON` and is logged as `ok" --title "Fix the parser bug`.

There is a second effect. The `--body` / `-b` alternative is not anchored, so a PR body that shows the command in inline code (``Use `gh pr create --body 'QA-Override: …'` to bypass``) counts as a real override. The docs say an override does not count "inside a code fence or backticks". The Known-gaps entry admits "matched anywhere on a line" but names only the indented-code-block case.

**Evidence:**
At 9f64ce8:
- `hooks/pr_command_parse.py:58`: `r"""(?:^ {0,3}|(?:--body|-b)(?:=|[ \t]+)["']?(?:\$\([ \t]*(?:echo|printf)[ \t]+["']?)?)"""`
- `hooks/pr_command_parse.py:59`: `r"QA-Override:[ \t]*([^\r\n]*)"`
- `hooks/pr_command_parse.py:131`: `return _OVERRIDE_TAIL.sub("", m.group(1)).strip()`
- `hooks/pr_qa_gate.py:84`: `if len(reason) >= MIN_REASON:`
- `docs_site/docs/hooks.md:188-189`: `counts only at the start of a line, or right after \`--body\` / \`-b\`, and not` / `inside a code fence or backticks.`

I piped these commands to `hooks/pr_qa_gate.py` in a scratch repo with no record:
```
'gh pr create --body "QA-Override: ok" --title "Fix the parser bug"' -> find_override 'ok" --title "Fix the parser bug'  gate: ALLOW
'gh pr create --title "Fix the parser bug" --body "QA-Override: ok"' -> 'ok'                                 gate: DENY (too short, 2 chars)
"gh pr create -b 'QA-Override: yes' --base main --fill"              -> "yes' --base main --fill"          gate: ALLOW
--body 'Docs: run `gh pr create --body "QA-Override: quote the user words here"` to bypass.'               gate: ALLOW
```
`overrides.log` got `"reason": "ok\" --title \"Fix the parser bug"` and `"reason": "quote the user words here\"\` to bypass."`.

**Impact:**
The 15-character rule exists to stop a lazy override. It now depends on where `--body` sits among the flags. Agents usually put `--title` and `--base` after `--body`, so on the common shape the rule does not apply. The log then holds flag text instead of the user's words, and the next session's nudge shows it. A PR that documents the gate with an inline-code example skips the gate. Both outcomes still need the literal `QA-Override:` string, so this is a guardrail weakness, not a bypass of intent.

**Reproduction Steps:**
1. In a repo with no record, pipe `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"gh pr create --body \"QA-Override: ok\" --title \"Fix the parser bug\""}}` into `python hooks/pr_qa_gate.py`.
2. Expected: deny, "reason is too short (2 chars)". Actual: no output (allow), and one override line is logged.
3. Swap the flag order (`--title … --body "QA-Override: ok"`). This one correctly denies as too short.

**Recommended Fix:**
Take the inline reason from the parsed `--body` / `-b` value instead of the raw line:
- have `_gh_pr_create` keep the `--body` value (shlex has already given exact boundaries);
- run `find_override` on it as a body, with the line-start rule only;
- drop the `(?:--body|-b)…` alternative from `_OVERRIDE`.

The raw-command search is still needed for heredoc bodies (they are blanked before tokenising), and those lines already start with the marker. This fixes the padding and the inline-code case together. Add both commands above to TA3.

---

### [MINOR] `cd "$VAR"` and `popd` send the gate to the wrong directory, and a non-repo there still allows

**Category:** Bug
**File(s):** `hooks/shell_text.py:51`, `hooks/shell_text.py:193-194`, `hooks/pr_qa_gate.py:202-205`, `docs_site/docs/hooks.md:223-224`
**Confidence:** [VERIFIED]
**Status:** New. The code predates the range. The docs claim and the "only git's own answer may allow" contract were added in this range.

**Description:**
`chdir` returns the *event* cwd whenever the target contains `$`, which is the session's cwd and not the current tracked one. `CD_BASH` tracks `cd` and `pushd` but not `popd`, so after `pushd X; popd` the gate still evaluates `X`. In both cases the gate evaluates a directory the command does not run in. If that directory is not a git repository, `_check` takes the "not in a git repo; not gating this PR" branch and allows. bfbb4ac narrowed D5 so that only git's own "not a git repository" answer may allow, and a2ade17 documents "A `cd` before the PR command is tracked, so the gate checks the repo the command will run in". Neither the fail-open list nor the Known gaps mention these two forms.

**Evidence:**
At 9f64ce8:
- `hooks/shell_text.py:51`: `CD_BASH = frozenset({"cd", "pushd"})`
- `hooks/shell_text.py:193`: `if not target or target == "-" or "$" in target:`
- `hooks/shell_text.py:194`: `return event_cwd`
- `hooks/pr_qa_gate.py:202-205`: `if store is None:` / `print(f"pr_qa_gate: {req.cwd} is not in a git repo; not gating this PR",` / `file=sys.stderr)` / `return None`
- `docs_site/docs/hooks.md:223-224`: ``A `cd` before the PR command is tracked, so the gate checks the repo the command`` / `will run in.`

This was a live run of the hook in a scratch layout, `e2e/` (not a repo) containing `e2e/repo` (a repo with no record) and `e2e/other` (not a repo):
```
cwd=e2e       'cd "$PWD/repo" && gh pr create --fill'      -> ALLOW  (stderr: ...\e2e is not in a git repo; not gating this PR)
cwd=e2e/repo  'pushd ../other; popd; gh pr create --fill'  -> ALLOW  (stderr: ...\e2e\other is not in a git repo; not gating this PR)
cwd=e2e       'cd repo && gh pr create --fill'             -> DENY   (control)
```

**Impact:**
A PR opens with no verdict when the session's working directory is a non-repo parent (a projects folder, or home) and the agent changes into the repo through a variable (`cd "$REPO"`, `cd "$PWD/x"`). A `pushd … popd` pair has the same effect. This is the same fail-open class as the prior report's second finding, reached through a different `cd` spelling. It is less likely than `cd missing`, because a session cwd is usually the repo.

**Reproduction Steps:**
1. Create `parent/` (not a repo) containing `parent/repo` (a repo with no record).
2. Pipe `{"tool_name":"Bash","cwd":"<parent>","tool_input":{"command":"cd \"$PWD/repo\" && gh pr create --fill"}}` into the hook.
3. Expected: deny (gh runs in `repo`). Actual: allow, with the "not in a git repo" note.

**Recommended Fix:**
- When `chdir` cannot resolve a target (`$`, `-`), mark the cwd as unknown instead of resetting it to the event cwd.
- If a request with an unknown cwd reaches the "not a git repository" branch, deny with "cannot tell which repo this command runs in".
- Track `popd` by keeping a `pushd` stack (or treat `popd` as unknown).
- Add both forms to the Known gaps until they are fixed.

---

### [MINOR] `qa_verdict_store.py` is now 404 lines, against A2's "under 350 lines"

**Category:** Maintainability
**File(s):** `hooks/qa_verdict_store.py`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
Plan A2 sets `**Files**: \`hooks/qa_verdict_store.py\` (new, under 350 lines)`. The prior report recorded this as Met at 349 lines. bfbb4ac added `_run_git`, `_first_line` and `locate_store`, and widened `resolve_ref`; these are the fail-closed fixes the prior report asked for. The file is now 404 lines, over the plan's criterion and 4 lines over the repo's 400-line module tripwire. The 244b72f commit message acknowledges the tripwire ("cohesive … git-helper split noted as a follow-up"), and CI's module gate passed. The plan was not amended (its last change is d743987).

The growth is cohesive. The store still has one reason to change: records plus the git lookups they need. Under the charter's plan-conformance rule, though, a criterion that is no longer met is a finding.

**Evidence:**
- `wc -l hooks/qa_verdict_store.py` at 9f64ce8 prints `404`.
- `.sisyphus/plans/post-build-qa.md:282`: `**Files**: \`hooks/qa_verdict_store.py\` (new, under 350 lines)`

**Impact:**
The plan and the code disagree. The next change to the store will cross the tripwire again with no plan bar to measure against.

**Reproduction Steps:**
1. `wc -l hooks/qa_verdict_store.py`

**Recommended Fix:**
Either amend A2's line criterion to reflect the fail-closed work, or do the noted follow-up. Moving `_run_git`, `_git`, `_rev`, `locate_store`, `resolve_ref` and `default_base` into a small `qa_git.py` also gives the gate and recorder public names to import (see the INFO below).

---

### [INFO] Piping text into a shell (`echo "gh pr create …" | bash`) is not detected and not documented

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:216-217`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_hides_pr_create` returns early for `INERT` command words such as `echo` and `printf`. That is right for a segment on its own, but the pipe splits `echo "gh pr create" | bash` into two segments. The shell that runs the text has no arguments, so neither segment is flagged. `bash -c`, `xargs` and `eval` are caught; this form is not, and it is not in the Known gaps.

**Evidence:**
- `hooks/pr_command_parse.py:216`: `if prog(words[idx]) in INERT:`
- `hooks/pr_command_parse.py:217`: `return False`
- Probe: `'echo "gh pr create --fill" | bash' -> []` and `'printf "gh pr create --fill" | sh' -> []`. Live hook run: ALLOW.

**Impact:**
This is an unlikely shape for an agent to write by accident, which is why it is INFO and not Minor. The docs' list of what is recognised implies it is covered.

**Reproduction Steps:**
1. Pipe `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"echo \"gh pr create --fill\" | bash"}}` into the hook, in a repo with no record.
2. Expected: deny. Actual: allow.

**Recommended Fix:**
When a segment's command word is in `RUNNERS` and has no script argument, and the previous segment was joined by `|` and holds an `INERT` word whose arguments match `_PR_CREATE`, return `KIND_UNPARSED`. Alternatively, list the form in the Known gaps.

---

### [INFO] The prior report's INFO items are still open

**Category:** Maintainability / Performance
**File(s):** `hooks/pr_qa_gate.py:36-39`, `hooks/pr_qa_gate.py:186-187`, `scripts/record_qa_verdict.py:105`, `hooks/qa_override_nudge.py`
**Confidence:** [VERIFIED]
**Status:** Open

**Description:**
None of the four prior INFO items was in scope for these commits. All four are unchanged:
- The imports are still eager. `hooks/pr_qa_gate.py:36`: `from pr_command_parse import ParseError, PrRequest, find_override, is_candidate, parse`. The split adds `shell_text`, whose only new stdlib import is `tempfile`, and `qa_verdict_store` already loads that.
- A short override still denies before the verdict is read. `hooks/pr_qa_gate.py:186`: `if short is not None and not reason:`
- D11's nudge line is still not built, and D11 still says it is (`.sisyphus/plans/post-build-qa.md:146`).
- The gate and the recorder still use private store helpers. `hooks/pr_qa_gate.py:38`: `_git, _rev, append_override, default_base, is_exempt, read_record, resolve_ref,` and `scripts/record_qa_verdict.py:105`: `m = _SUMMARY_RE.search("\n".join(store._visible_lines(text)))`

**Impact:**
The same as in the prior report.

**Reproduction Steps:**
See the prior report.

**Recommended Fix:**
The same as in the prior report. The `qa_git.py` split from the third finding would also close the private-helper item.

---

## Prior Findings Status

| Prior finding | Status | Evidence at 9f64ce8 |
|---|---|---|
| [MINOR] Shell syntax (`if`, `{ }`, `!`, `nice -n`, `env -u`, loops), `gh pr new` and quoted `gh.exe` get past | **Fixed** | `shell_text.py:31-32` `_SHELL_KEYWORDS`, `:35-42` `_WRAPPER_VALUE_FLAGS`, `pr_command_parse.py:42` `pr\s+(?:create\|new)`; all 8 prior probe commands now parse to `gh_pr_create` |
| [MINOR] `cd` into a missing dir reads as "not a repo"; git failures fail open | **Fixed** | `shell_text.py:200` `return new if os.path.isdir(new) else cwd`; `qa_verdict_store.py` `locate_store` returns `(None, cause)` on everything except "not a git repository"; `pr_qa_gate.py:199` `if store_error:  # D5: only a positive "not a git repository" may allow`. Live: `cd zz_nonexistent; gh pr create` → DENY; a missing event cwd → DENY "could not determine whether … is a git repository" |
| [MINOR] Git Bash `--body-file` paths read from the wrong file | **Fixed** | `shell_text.py:208-210` `native_path` maps `/tmp/` to `tempfile.gettempdir()` and `/c/` to `C:/`; probe with `/tmp/<scratch>/b.md` and `/c/…/b.md` both read the real file. On this machine `cygpath -w /tmp` and `gettempdir()` agree (`%LOCALAPPDATA%\Temp`) |
| [MINOR] A prose mention of `QA-Override: <reason>` counts | **Fixed** for line-start and placeholder forms (`pr_qa_gate.py:72` `_PLACEHOLDER.match`, line-anchored `_OVERRIDE`, fence and indented-code skipping); the inline `--body` variant is still reachable, see the first finding | probe: `` `QA-Override: <reason>` (15+ chars…) `` → `None`; `QA-Override: <reason> is how you bypass…` → rejected as placeholder |
| [MINOR] Already-logged bypasses (timeout, subshell cd leak, `gh -R`, `bash -c`/`xargs`, multiline `gh api`, graphql, `--dry-run`) | **Fixed** except graphql (documented limitation) and `--dry-run` (false deny, fails safe) | probes: `timeout 60 …` → `gh_pr_create`; `(cd ../other); gh pr create` → DENY in the repo; `gh -R o/r pr create` → `gh_pr_create`; `bash -c`, `xargs` → `unparsed`; continuation-split `gh api` → `gh_api` |
| [INFO] Eager imports | Open | see the last INFO |
| [INFO] Short override denies a PASS tree | Open | see the last INFO |
| [INFO] D11 nudge line | Open | see the last INFO |
| [INFO] Private store helpers; Codex regeneration | Open (helpers) / justified (regeneration) | see the last INFO |

The prior report had no Critical or Major findings.

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| A2 | Store under 350 lines | Partial | 404 lines (third finding) |
| A2 | `resolve_ref` total; never raises | Met | `qa_verdict_store.py` `resolve_ref` rejects a leading `-` (no option injection into `rev-parse`); `locate_store` wraps everything in `except Exception` |
| A3 | Prefilter is one regex search and never raises | Met | `pr_command_parse.py:101-102` `_CANDIDATE.search(CONTINUATION.sub("", cmd))` inside `try/except Exception: return False` |
| A3 | `ParseError` only for an unreadable PR creation (D5) | Met | `pr_command_parse.py:174-175`, `:193-194`; the new `KIND_UNPARSED` backstop (`:207-209`) fails closed without raising |
| A3 | `shell_write_targets.py` and `check_file_guard.py` unchanged; parser under 400 lines | Met | neither appears in `git diff --stat 921e24e..HEAD`; `pr_command_parse.py` 330 lines, `shell_text.py` 210 |
| A5 | Recorder: `--base` resolution, exit 2 on an unresolvable explicit base, under 250 lines | Met | `record_qa_verdict.py:138-145`; 207 lines |
| A7 | D4/D5 fail-closed after positive identification; a valid override allows even on a git error (unlogged) | Met (see the second finding for a cwd-tracking edge) | `pr_qa_gate.py:190-201` |
| A9 | Docs: detection forms, override placement, fail-open list, Known gaps, `--head`/`--base` forms, `shell_text.py` source link | Met (two forms missing from the Known gaps: the second finding and the first INFO) | `docs_site/docs/hooks.md:164-272` |
| A6 | Orchestrator: override placement rule | Met | `agents/orchestrator.md:824-826` "Put it at the start of its own line in the body …" |
| User decision | Indented-code overrides ignored, same rule as fences | Met | `pr_command_parse.py:55-58`; test `test_override_inside_an_indented_code_block_does_not_count`; probe: 4 spaces or a tab → `None` |
| User decision | FAIL blocks; draft gated; UNVERIFIED Critical/Major → PASS_WITH_FINDINGS | Met (unchanged in range) | `pr_qa_gate.py:131` `if rec["verdict"] == "FAIL":` |
| — | Unplanned: `hooks/shell_text.py` split (244b72f) | Justified (user-requested "split it now"; a verified pure move) | AST comparison below |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| `shell_text.py` split is a pure move (memory note `~/.claude/memory/repo/nescio-ai/pure-move-claims-need-content-proof.md`) | Pass | I parsed `244b72f^:hooks/pr_command_parse.py` and HEAD's `shell_text.py` / `pr_command_parse.py` with `ast`, applied the `_x → x` renames and compared whitespace-normalised source. All 23 moved names (`_DURATION` … `_native_path`) are identical; nothing in `shell_text.py` is new; no remaining `pr_command_parse` definition changed. The only other edits are the import block and the renamed call sites |
| No call site still uses an old private name | Pass | Grep for all 21 old names outside `docs/reports/` finds only the definitions that kept their underscore inside `shell_text.py` and one plan prose mention (`.sisyphus/plans/post-build-qa.md:295`) |
| Hook imports from an installed `~/.claude/hooks` | Pass | `install.py:67` links the whole `hooks/` directory, so `shell_text.py` ships with it. Running a copy of `hooks/*.py` from `<scratch>/home/.claude/hooks/pr_qa_gate.py` (cwd outside the repo, wired as `<interpreter> <script>`, no `-I`): a candidate command → deny JSON, rc 0; `ls` → silent, rc 0. With `python -I` the sibling import fails, but `install.py` never wires `-I` (`install.py:758` `"command": interpreter` plus script args) |
| Memory note "hooks siblings are two module objects" | Pass | `tests/test_pr_qa_gate_hardening.py:378` patches `qstore` (bare `qa_verdict_store`), the same object `pr_qa_gate` imports `locate_store` from; `:419` patches `qstore.subprocess.run`, the global module. No test patches a `shell_text` name, so the split did not leave a patch silently no-opping |
| Gate-related test suites | Pass | 244 tests (parser, store, recorder, nudge, install, charters) plus 133 (gate fixtures, run with `tests/` on `PYTHONPATH`): all OK. `ruff check` on the five touched modules: clean |
| Fail-closed contract after positive identification (D5) | Warning | Holds for git errors, a missing cwd and unparseable PR text. A wrongly tracked cwd that is not a repo still allows (second finding) |
| Verdict lifecycle (record → gate → report-only carry-over) | Pass | Unchanged in range apart from `_resolve_head`'s fallback to `resolve_ref`, which only adds candidates after the original two |

## Recommendations

1. Read the inline override reason from the parsed `--body` value, and drop the raw-line `--body` / `-b` regex alternative (first finding). This is the cheapest fix with the most effect.
2. Treat an unresolvable `cd` target, and `popd`, as an unknown cwd. Deny when an unknown cwd lands on "not a git repository" (second finding).
3. Amend A2's line criterion, or split the git helpers into `qa_git.py`, which also closes the private-helper INFO (third finding).
4. Add `echo … | bash` and the two `cd` forms to the hooks.md Known gaps until they are fixed.

## Files Reviewed

- `hooks/shell_text.py`, `hooks/pr_command_parse.py` (at HEAD and at `244b72f^`), `hooks/pr_qa_gate.py`, `hooks/qa_verdict_store.py` (diff, `locate_store`, `resolve_ref`), `scripts/record_qa_verdict.py` (diff)
- `install.py` (`LINKS`, hook command construction)
- `docs_site/docs/hooks.md` (diff and lines 164-272), `agents/orchestrator.md` (diff), `agents/reviewer.md` (worktree charter)
- `tests/test_pr_command_parse.py`, `tests/test_pr_qa_gate_hardening.py`, `tests/_pr_qa_gate_fixture.py` (imports, patches, override tests); all gate-related suites run
- `.sisyphus/plans/post-build-qa.md` (A2, D11, A10 excerpts)
- `docs/reports/2026-12-24-0121-post-build-qa-gate.md` (prior report)
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`, `pure-move-claims-need-content-proof.md`, `hooks-siblings-are-two-module-objects.md`
