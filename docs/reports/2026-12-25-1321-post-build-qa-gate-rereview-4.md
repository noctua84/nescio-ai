# QA Audit Report: Post-build QA, PR A (fourth re-review: runner cd and heredoc terminator)

**Date:** 2026-12-25
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-25-1236-post-build-qa-gate-rereview-3.md`. Commits `260f07c..958dd9f` on `claude/qa-agent-playtesting-design-7929b2`: a51daea and e46f3c4 (tests), 2481496 (fix), 958dd9f (docs). This is a short confirmation pass. It confirms prior Minors 1 and 2, checks the fix's own risk, and carries the rest forward.
**Commit:** 958dd9f4aad29094ec420e4b2f637c24f6db6a10
**Tree:** 1a4308ce96bbef00501a80ce03d57a3d72b0cee9
**Verdict:** PASS_WITH_FINDINGS — two Minor findings (one new, one carried), no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 2 Minor | 6 Info

## Executive Summary

Both targeted Minors are fixed:
- **Prior Minor 1.** A `cd` inside `bash -c`, `sh -c`, `eval`, `nice bash -c`, `xargs sh -c`, `pwsh -c` or `cmd /c`, or in an unparseable command, now gets the unknown-cwd deny from a recorded repo.
- **Prior Minor 2.** `EOF)"` and `EOF)" --base main` parse again, and their overrides count and are logged.

All 302 tests in the `test_pr_*` suites pass, and ruff is clean.

The widened terminator brings a new Minor of its own. The gate now ends a heredoc at any line that starts with the delimiter word followed by a non-word character (`EOF; …`, `EOF foo`, `PR A adds…`). Bash does not; I checked this with Git Bash 5.2.37. In bash, only `EOF)` inside a substitution closes early. This gap goes both ways:
- **False ALLOW.** A body line `EOF; <<X` makes the gate swallow a top-level `gh pr create` that bash really runs. The gate silently allows it, with no verdict and no override. Before this range, it denied.
- **False deny.** A body line such as `PR A adds…` (delimiter `PR`) or `EOF foo` cuts the body short. A valid override after that line no longer counts.

The cost of making `cwd_changed` command-wide is a handful of rare false denies, and no crew idiom is affected (Info).

## Findings

### [MINOR] The widened heredoc terminator ends a body where bash does not, which can hide a real `gh pr create` (false ALLOW) or drop a real override

**Category:** Regression / Bug
**File(s):** `hooks/shell_text.py:124`, `hooks/shell_text.py:130`, `hooks/shell_text.py:134`
**Confidence:** [VERIFIED]
**Status:** New. This is a side effect of 2481496.

**Description:**
`take_heredocs` now accepts as the terminator any line whose stripped text starts with the delimiter word, followed by a non-word character. It resumes scanning right after the word, so the rest of the line becomes command text.

Bash 5.2 does not end a heredoc there, at top level or inside `$(…)`. The only extra form bash accepts is the delimiter followed by the `)` that closes the substitution. The fix targeted exactly that form, but the regex is far broader. When the gate's heredoc ends early, the following body lines become "command text":
1. A `<<X` on the false terminator line opens a heredoc that only the gate sees. Its body swallows the real commands that follow, including a real `gh pr create`. That is a false ALLOW.
2. Any PR-body line that begins with the delimiter word and punctuation or a space cuts the body short. An override below that line is lost, which is a false deny. The rest of the body is then parsed as shell, so an apostrophe turns it into a ParseError. If the body contains the word `cd`, the result is the unknown-cwd deny (see the Info below).

**Evidence:**
At 958dd9f:
- `hooks/shell_text.py:124`: `delim = re.compile(re.escape(word) + r"(?!\w)")`
- `hooks/shell_text.py:130`: `if delim.match(raw.lstrip()):`
- `hooks/shell_text.py:134`: `end = idx + len(raw) - len(raw.lstrip()) + len(word)`

At 260f07c, the line had to fully match: `delim = re.compile(re.escape(m.group(2)) + r"[\s)\"']*$")`.

Real Git Bash 5.2.37 (`⏎` is a newline):
```
cat <<'EOF'⏎EOF; <<X⏎EOF⏎echo RAN-AFTER⏎X   -> prints "EOF; <<X", then RAN-AFTER runs
cat <<'EOF'⏎line1⏎EOF foo⏎line3⏎EOF          -> prints all three lines (EOF foo is body)
x="$(cat <<'EOF'⏎a⏎EOF; echo inner⏎b⏎EOF⏎)"  -> x is "a⏎EOF; echo inner⏎b"
```

Gate probes through `gate.evaluate`, using the fixture layout. Repo `B` has no record; repo `A` has a PASS record. The table compares HEAD with 260f07c (extracted with `git archive`):
```
(B) cat <<'EOF'⏎EOF; <<X⏎EOF⏎gh pr create --fill⏎X
    HEAD: parse -> []  ALLOW (silent)          260f07c: DENY missing verdict
(B) cat <<'EOF'⏎EOF; cat <<'Y'⏎QA-Override: <30 chars>⏎EOF⏎gh pr create --fill⏎Y
    HEAD: []  ALLOW (silent)                   260f07c: DENY missing verdict
(B) cat <<'EOF'⏎EOF; gh pr create --body-file - <<'Y'⏎QA-Override: <30 chars>⏎EOF⏎gh pr create --fill⏎Y
    HEAD: ALLOW, override logged (bash runs `gh pr create --fill` with no override)
                                               260f07c: DENY missing verdict
(B) gh pr create --title t --body-file - <<'EOF'⏎Summary⏎EOF foo⏎QA-Override: <30 chars>⏎EOF
    HEAD: DENY missing verdict                 260f07c: ALLOW (bash feeds the override)
(B) gh pr create --title t --body-file - <<'PR'⏎PR A adds a thing.⏎⏎QA-Override: <30 chars>⏎PR
    HEAD: DENY missing verdict                 260f07c: ALLOW
```

**Impact:**
- **False ALLOW.** A body line must start with the delimiter word plus punctuation, and must also carry `<<`. An agent will not write that by accident, so this is the same contrived class as the carried quoted-`<<EOF` Minor, and the rating stays Minor. But it is a new, fully silent bypass in a range that only meant to fix `EOF)"`.
- **False deny.** This is more plausible in normal use: a short delimiter (`PR`, `BODY`, `END`, `MSG`) with a body line that starts with that word. The crew docs use `<<'EOF'`, which keeps the risk low, but the deny says "missing verdict", so the agent cannot tell that its override was lost.

**Reproduction Steps:**
1. In a repo with no record, pipe the first command above, as a Bash event, into `python hooks/pr_qa_gate.py`.
2. Expected: deny, "missing verdict", because bash runs `gh pr create --fill`. Actual: no output (allow).

**Recommended Fix:**
Accept only what bash accepts, plus the one comsub form:
- the delimiter followed by optional blanks and end of line, or
- the delimiter followed by optional blanks and `)`.

For example: `re.escape(word) + r"(?=[ \t]*(?:\)|$))"`. Keep resuming right after the word, so `)" --base main` stays command text.

Separately, and pre-existing: `raw.lstrip()` lets a space-indented `  EOF` end a `<<` heredoc, and bash does not allow that (it strips only tabs, and only for `<<-`). Consider stripping only tabs, and only for `<<-`.

Add the five probes above as tests: the first three must deny, and the last two must allow.

---

### [MINOR] A quoted or commented `<<EOF` is still taken as a heredoc on the PR command (carried)

**Category:** Bug
**File(s):** `hooks/shell_text.py:18`
**Confidence:** [VERIFIED]
**Status:** Open (prior Minor 3). This range does not touch `_HEREDOC`.

**Description / Evidence:**
This is unchanged from the prior report. Re-probed at 958dd9f in repo `B` (no record):
```
gh pr create --title "a <<EOF" --fill⏎QA-Override: <30 chars>⏎EOF   -> ALLOW, logged (heredoc_text set)
gh pr create --fill # <<EOF⏎QA-Override: <30 chars>⏎EOF             -> ALLOW, logged
```
At 958dd9f, `hooks/shell_text.py:18` still reads `_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")`, with no quote or comment awareness.

**Recommended Fix:** As before: find `<<` only outside quotes and before a `#` comment. This fix and the terminator fix above both close silent-swallow paths into the same "the gate sees a heredoc that bash does not" class, so it makes sense to do them together.

---

### [INFO] Cost of `cwd_changed` being command-wide: a few rare false denies; crew idioms unaffected

**Category:** Bug / Documentation
**File(s):** `hooks/pr_qa_gate.py:205`, `hooks/pr_command_parse.py` (the `moves` accumulation in `_scan`), `hooks/pr_qa_gate.py` (the ParseError request in `evaluate`), `docs_site/docs/hooks.md:252-260`
**Confidence:** [VERIFIED]
**Status:** New. This follows from 2481496, as intended.

**Description:**
- **Any `cd` anywhere counts.** `moves` accumulates over every segment and is applied to every request (`return [replace(r, cwd_changed=True) for r in found] if moves else found`). A runner or backstop request is therefore made unknown by any `cd` anywhere in the command. That includes a `cd` the tracker followed exactly, and one that comes after the runner.
- **The ParseError path is broader still.** It uses `changes_directory(raw)`, which matches a standalone `cd` word anywhere in the raw text, heredoc bodies included.

Probes from recorded repo `A`:
```
cd <abs A> && bash -c 'gh pr create --fill'          DENY unknown   (allowed before 2481496)
bash -c 'gh pr create --fill'; cd ..                 DENY unknown
cd <abs A> && xargs gh pr create --fill < /dev/null  DENY unknown
echo see cd notes; gh pr create --title "x --fill    DENY unknown   (ParseError; without the cd word it allows)
cd <abs A> && gh pr create --fill                    ALLOW          (gh as the command word is unaffected)
cd <abs A> && timeout 120 / command / nohup / GH_PROMPT_DISABLED=1 gh pr create --fill   ALLOW
cd <abs A> && git push -u origin feature && gh pr create --title t --body-file body.md     ALLOW
cd <abs A> && gh pr create --body "$(cat <<'EOF'⏎Run cd docs then build.⏎it's done⏎EOF⏎)"  ALLOW
```

**Cost:** Low. It only affects a `gh pr create` that the parser cannot read (one inside a runner string, behind `xargs`, or unparseable) together with any directory word. The crew's documented PR commands never take that shape:
- `agents/orchestrator.md:820`: `` outside the repo and open it with `gh pr create --body-file <tmpfile>` — this ``
- `commands/harvest-memory.md:344`: `gh pr create --base main`

Every deny fails closed, and a valid heredoc override still allows (unlogged).

There are two small mismatches:
- `hooks.md:259-260` advises "`cd` to a literal path first", but that does not help a runner request, which denies whatever `cd` comes first. The docs do not say this.
- For a ParseError request, the deny names the repository ("could not tell which repository"), not the unbalanced quote, so the agent is pointed at the wrong fix.

**Recommended Fix:**
- In `hooks.md`, add one sentence: any `cd` in the same command makes a runner or unparseable PR command unknown.
- Optionally, set `cwd_changed` for a runner request from its own segment's `mentions_chdir`, not the accumulated `moves`. A tracked top-level `cd` already sets that request's `cwd`. This is a design choice, not a defect.

---

### [INFO] Heredoc-on-segment edges (carried)

**Category:** Bug / Maintainability
**Confidence:** [VERIFIED]

**Status:** Open, unchanged. Re-probed at 958dd9f:
- `gh pr create --fill <<'EOF'⏎QA-Override: …⏎EOF` → ALLOW, logged, even though gh does not read stdin.
- `bash <<'EOF'⏎gh pr create --fill⏎EOF` → `[]`, ALLOW (heredoc fed to a shell, not listed as a known gap).

`hooks.md:192-194` still reads ``heredoc fed to another command, or inside a `bash -c '…'` / `xargs` string is not an`` / ``override``, which is inaccurate for a heredoc inside a `bash -c` string, as described in the prior report. The `<<-` tab-strip false deny is unchanged.

### [INFO] Contrived wrong-cwd shapes (carried)

**Category:** Bug / Maintainability
**Confidence:** [VERIFIED]

**Status:** Open. Re-probed from `A`: `env -vC ../repo gh pr create --fill` → `('unparsed', A, cwd_changed=False)` ALLOW; `function f { cd ../repo; }; f; gh pr create --fill` → ALLOW. `CDPATH` is not re-probed. `wrapper_chdir` is unchanged (`hooks/shell_text.py:321`: `elif wrapper == "env" and (w.startswith("-C") or w.startswith("--chdir")):`).

### [INFO] Broad directory-word detection (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged since the prior verified probe)

**Status:** Open, code unchanged in this range (`INERT` at `hooks/shell_text.py:48` still lists bash names only). Not re-probed under the PowerShell tool.

### [INFO] `--body-file "$TMPDIR/…"` / `$env:TEMP\…` not expanded (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged since the prior verified probe)

**Status:** Open, unchanged. It fails closed.

### [INFO] Dead `event_cwd`; eager imports; short override before verdict; D11 nudge; private helpers (carried)

**Category:** Bug / Maintainability
**Confidence:** [VERIFIED]

**Status:** Open. The import line grew (`hooks/pr_qa_gate.py:38`: `KIND_UNPARSED, ParseError, PrRequest, changes_directory, find_override, is_candidate,`); otherwise unchanged.

---

## Prior Findings Status

| Prior finding | Status | Evidence at 958dd9f |
|---|---|---|
| [MINOR] Runner / unparseable `cd` checked against the session repo | **Fixed** | `pr_qa_gate.py:205` `unreadable_move = req.kind == KIND_UNPARSED and req.cwd_changed`; `:206` `if req.cwd == UNKNOWN_CWD or unreadable_move:`. From recorded `A`, all of these → DENY "could not tell which repository": `bash -c`, `sh -c`, `eval`, `nice bash -c`, `echo ../repo \| xargs -I{} sh -c 'cd {} && …'`, `pwsh -c`, `cmd /c`, and the ParseError `cd ../repo && gh pr create --title "x`. Controls: `bash -c 'gh pr create --fill'` in `A` → ALLOW; a tracked `cd ../repo && gh …` → missing verdict (B). Covered by `RunnerCdFromRecordedRepoTest`, `UnparseableCdFromRecordedRepoTest`, `RunnerCdWithOverrideTest`, `RecordedRepoControlTest` |
| [MINOR] `EOF)"` regression: override no longer counted | **Fixed**, but with a new over-broad terminator (first finding) | `shell_text.py:134` resumes after the word. `--body "$(cat <<'EOF'⏎…QA-Override…⏎EOF)" --base main` in `B` → ALLOW, with only the reason logged. `cd ../repo && … EOF)"` from `A` now parses (no longer ParseError → ALLOW) and denies for a missing verdict in `B`. Covered by `HeredocTerminatorSharesLineTest` |
| [MINOR] Quoted / commented `<<EOF` taken as a PR heredoc | Open | Second finding |
| [INFO] Heredoc-on-segment edges | Open | Carried Info |
| [INFO] Contrived wrong-cwd shapes | Open | Carried Info |
| [INFO] Directory-word detection | Open | Carried Info |
| [INFO] `$TMPDIR` body-file | Open | Carried Info |
| [INFO] Dead `event_cwd` and earlier items | Open | Carried Info |

The prior report had no Critical or Major findings.

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Ordinary orchestrator / agent PR commands | Pass | From `A`: `gh pr create --fill`; a `cd <abs A> &&` prefix (also with `git push` first); `timeout` / `command` / `nohup` / env-prefix wrappers; the canonical `--body "$(cat <<'EOF' … EOF⏎)"`, including a body with `cd` and `it's` → ALLOW. From `B`: `EOF)"` with and without `--base main` → ALLOW, logged |
| Heredoc terminator matches bash | **Fail** | First finding. Three false ALLOWs and two false denies, all new compared with 260f07c |
| Unknown cwd: valid override allows, unlogged | Pass | `test_heredoc_on_the_runner_segment_allows_unlogged`; runner `--body-file` is not read (`test_absolute_body_file_inside_the_runner_is_not_read`), as the user decided |
| Hooks-sibling module identity (memory `hooks-siblings-are-two-module-objects.md`) | Pass | The new tests patch nothing and import through the shared fixture |
| Tests and lint | Pass | `python -m unittest discover -s tests -p "test_pr_*.py"`: 302 OK. `ruff check` on the three hooks and the new test file: clean. Module sizes: `pr_command_parse.py` 374, `shell_text.py` 344, `pr_qa_gate.py` 288 (all under the 400 tripwire) |

## Recommendations

1. Narrow the terminator to the delimiter plus optional blanks, then end of line or `)` (first finding). Add the five probes as tests.
2. Fix quote- and comment-blind `<<` detection (second finding). It belongs to the same class, so do it in the same change.
3. Add one sentence to `hooks.md` saying that any `cd` in the command makes a runner or unparseable PR command unknown (Info).
4. Clear the carried Infos when convenient.

## Files Reviewed

- `git diff 260f07c..958dd9f` (hooks/shell_text.py, hooks/pr_qa_gate.py, docs_site/docs/hooks.md, tests/test_pr_qa_gate_runner_cd_and_heredoc_terminator.py)
- `hooks/shell_text.py` (`take_heredocs`, `command_word`, `wrapper_chdir`, `mentions_chdir`, `CHDIR_TEXT`), `hooks/pr_command_parse.py` (`_scan`, `_hides_pr_create`, `changes_directory`), `hooks/pr_qa_gate.py` (`_check`, `evaluate`) at 958dd9f
- `hooks/` and `tests/` at 260f07c, extracted to a scratch directory with `git archive` for side-by-side probes
- `tests/_pr_qa_gate_fixture.py`
- `docs_site/docs/hooks.md:184-262`, `agents/orchestrator.md:820`, `commands/harvest-memory.md:312-344`
- `docs/reports/2026-12-25-1236-post-build-qa-gate-rereview-3.md` (prior report), `agents/reviewer.md` (worktree charter, re-review mode)
- `~/.claude/memory/repo/nescio-ai/` (`hooks-siblings-are-two-module-objects.md`)
- Live probes: about 35 commands through `gate.evaluate` at both refs, in a `mktemp -d` scratch layout, plus five Git Bash 5.2.37 runs to check how bash ends a heredoc
