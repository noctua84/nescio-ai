# QA Audit Report: Post-build QA, PR A (fifth re-review: heredoc terminator and here-string)

**Date:** 2026-12-25
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-25-1321-post-build-qa-gate-rereview-4.md`. Commits `24a31cf..d500044` on `claude/qa-agent-playtesting-design-7929b2`: c6162a5 (fix) and 967bb4e (tests) narrow the heredoc terminator; fc3e326 (fix) and d500044 (tests) stop `<<<` from being read as a heredoc. This is a short confirmation pass. It re-runs the prior new Minor's probes, checks the fix's own risk, and carries the rest forward.
**Commit:** d50004433a99956cb9c957ab40a84f05c50babb9
**Tree:** cea0764b508e7bb827dac6d13b9d321bc79eb724
**Verdict:** PASS_WITH_FINDINGS — two Minor findings (both carried and pre-existing, one narrowed and one widened in scope), no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 2 Minor | 6 Info

## Executive Summary

The prior new Minor is fixed for every probe it named. `EOF; <<X` and its two variants now deny. The `PR` delimiter, `EOF foo` and `  EOF` under `<<` now allow, and the override is logged. `EOF)"` and `EOF)" --base main` still allow. The `<<<` here-string false ALLOW is fixed. None of the legitimate forms I tried is falsely denied: the canonical `--body "$(cat <<'EOF' … EOF⏎)"` form, `<<-` with tab-indented terminators, CRLF, unquoted and double-quoted delimiters, `-<<'EOF'` and `<< 'EOF'`. All 312 `test_pr_*` tests pass, and ruff is clean.

Two residual terminator forms still end a heredoc where bash does not, so the terminator Minor stays open in a narrower form:
- the delimiter followed by trailing blanks (`EOF ` and `EOF⇥`). My own recommended regex let these through.
- `EOF)` at top level, outside any `$(…)`.

Both are silent false ALLOWs when built on purpose. Both behave the same at 24a31cf, so this range did not introduce them. The builder's suspicion is confirmed: arithmetic `$((1<<X))` is read as a heredoc and can hide a `gh pr create`. I have classed it under the carried quoted/commented `<<EOF` Minor, together with a newly found same-line second heredoc (`cat <<'A' <<'B'`).

## Findings

### [MINOR] The heredoc terminator still accepts trailing blanks and a top-level `EOF)`, which bash does not (carried, narrowed)

**Category:** Bug
**File(s):** `hooks/shell_text.py:128`
**Confidence:** [VERIFIED]
**Status:** Open, narrowed. Every probe in the prior report is fixed. The two residual forms below are pre-existing: they give the same result at 24a31cf.

**Description:**
The new terminator test is the delimiter word, then optional blanks, then `)` or the end of the line. Git Bash 5.2.37 does not accept two parts of this:
1. **Trailing blanks before the end of the line.** Bash requires the line to be exactly the delimiter, at top level and inside `$(…)`. Blanks before `)` are fine inside `$(…)`. The prior report recommended `[ \t]*` in front of both alternatives, and that recommendation was wrong for the end-of-line case.
2. **`)` at top level.** Bash ends the body at `EOF)` only when the heredoc sits inside a command substitution. At top level, `EOF)` is a body line. The gate cannot tell the two cases apart, so it accepts `EOF)` everywhere.

In both cases the gate ends the body early, and the rest of the body becomes "command text". A `<<Y` there opens a heredoc that only the gate sees, and it swallows a real `gh pr create`.

**Evidence:**
At d500044, `hooks/shell_text.py:128`: `delim = re.compile(re.escape(word) + r"(?=[ \t]*\r?(?:\)|$))")`

Real Git Bash 5.2.37 (`⏎` is a newline, `⇥` is a tab):
```
cat <<'EOF'⏎EOF ⏎cat <<'Y'⏎EOF⏎echo RAN-AFTER⏎Y   -> prints "EOF " and "cat <<'Y'", then RAN-AFTER runs
cat <<'EOF'⏎EOF)⏎cat <<'Y'⏎EOF⏎echo RAN-AFTER⏎Y   -> prints "EOF)" and "cat <<'Y'", then RAN-AFTER runs
x="$(cat <<'EOF'⏎a⏎EOF ⏎b⏎EOF⏎)"                   -> x is "a⏎EOF ⏎b"  (trailing blank: not a terminator in a comsub either)
x="$(cat <<'EOF'⏎a⏎EOF )"   and   EOF⇥)"            -> x is "a" (blanks before `)` are accepted, with a warning)
```

Gate probes through `gate.evaluate`, in the fixture layout (repo `B` has no record). Both refs give the same result:
```
(B) cat <<'EOF'⏎EOF ⏎cat <<'Y'⏎EOF⏎gh pr create --fill⏎Y      HEAD: ALLOW (silent)   24a31cf: ALLOW (silent)
(B) cat <<'EOF'⏎EOF⇥⏎cat <<'Y'⏎EOF⏎gh pr create --fill⏎Y      HEAD: ALLOW (silent)   24a31cf: ALLOW (silent)
(B) cat <<'EOF'⏎EOF)⏎cat <<'Y'⏎EOF⏎gh pr create --fill⏎Y      HEAD: ALLOW (silent)   24a31cf: ALLOW (silent)
(B) gh pr create --title t --body-file - <<'EOF'⏎Summary⏎EOF ⏎QA-Override: <30 chars>⏎EOF
                                                              HEAD: DENY missing verdict (bash feeds the override)
```
`take_heredocs` on the first probe returns `("cat <<'EOF' \x01HD0\x01 \ncat <<'Y' \x01HD1\x01", ['', 'EOF\ngh pr create --fill\n'])`. The real `gh pr create` ends up inside the gate-only body `Y`.

**Impact:**
The false ALLOW needs a body line that is exactly the delimiter plus a trailing blank or `)`, followed by a `<<` that opens a second heredoc. An agent will not write that by accident, so this is the same contrived class as before and the rating stays Minor. The false deny is plausible but rare: an editor or a model leaves a trailing space on a line that reads `EOF`, before the override line. That costs a confusing "missing verdict" deny, and it fails closed.

**Reproduction Steps:**
1. In a repo with no record, pipe the first gate probe, as a Bash event, into `python hooks/pr_qa_gate.py`.
2. Expected: deny, "missing verdict", because bash runs `gh pr create --fill`. Actual: no output (allow).

**Recommended Fix:**
- End-of-line alternative: no blanks. Use `\r?$`, not `[ \t]*\r?$`.
- `)` alternative: keep `[ \t]*\)`, but only when the heredoc operator sits inside an unclosed `$(`. For example, compare the counts of `$(` and `)` in the command text between the start of the segment and the operator. If that is too much machinery, accept the top-level `EOF)` gap as a documented limit. It fails open only for a deliberately crafted command.
- Add the three false-ALLOW probes above as tests that must deny, and the trailing-blank override probe as a test that must allow.

---

### [MINOR] A `<<` that bash does not treat as a heredoc is still read as one: a quoted or commented `<<EOF`, arithmetic `$((1<<X))`, and a second heredoc on the same line (carried, widened in scope)

**Category:** Bug
**File(s):** `hooks/shell_text.py:19`, `hooks/shell_text.py:115` (`m = _HEREDOC.search(command, pos)` in `take_heredocs`)
**Confidence:** [VERIFIED]
**Status:** Open (prior Minor 3). The here-string part is fixed by fc3e326. The arithmetic and same-line forms are newly identified, and both are pre-existing.

**Description:**
`_HEREDOC` is a bare regex. It does not know about quotes, comments or arithmetic, and the scan resumes after each body, so it misses a second operator on the same line. Each of these makes the gate's picture of the heredocs differ from what bash sees:
1. **Quoted or commented `<<EOF` (carried).** Re-probed at d500044 in `B`: `gh pr create --title "a <<EOF" --fill⏎QA-Override: <30 chars>⏎EOF` gives ALLOW, logged. `gh pr create --fill # <<EOF⏎…⏎EOF` gives ALLOW, logged.
2. **Arithmetic shift (the builder's suspicion, confirmed).** In `$((1<<X))` and `$((a << b))`, `<<X` and `<< b` match `_HEREDOC`. If a later line is exactly `X` (or `b`), everything up to that line becomes a gate-only body. Bash shifts and runs the following lines. With no such line, the match finds no terminator and is skipped. The common case is therefore harmless: `x=$((1<<n)) && gh pr create --fill` from `A` allows, and from `B` it denies.
3. **Second heredoc on the same line (new, pre-existing).** Bash reads `cat <<'A' <<'B'` as two bodies, one after the other. The gate resumes after the `A` terminator, past the `<<'B'` operator, so `B`'s body is parsed as commands. A `<<Z` inside that body then swallows a real `gh pr create`. Without one, the result is a false deny (`cat <<'A1' > /dev/null && gh pr create --body-file - <<'EOF'` with the override in the second body denies at both refs).

**Evidence:**
At d500044, `hooks/shell_text.py:19`: `_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")`

Git Bash 5.2.37:
```
n=2; x=$((1<<X))⏎echo RAN-AFTER⏎X              -> RAN-AFTER, then "X: command not found"
cat <<'A' <<'B'⏎a⏎A⏎b <<Z⏎B⏎echo RAN-AFTER⏎Z    -> prints "b <<Z", RAN-AFTER, then "Z: command not found"
```
Gate in `B` (no record), identical at HEAD and 24a31cf:
```
x=$((1<<X))⏎gh pr create --fill⏎X                       ALLOW (silent)
x=$((a << b))⏎gh pr create --fill⏎b                     ALLOW (silent)
cat <<'A' <<'B'⏎a⏎A⏎b <<Z⏎B⏎gh pr create --fill⏎Z       ALLOW (silent)   (HEAD)
```
`take_heredocs("x=$((1<<X))\ngh pr create --fill\nX", False)` returns `('x=$((1<<X \x01HD0\x01))', ['gh pr create --fill\n'])`.

**Impact:**
Each false ALLOW needs a crafted command, such as a line that is exactly the shift operand's name, or a stacked heredoc whose body carries `<<`. An agent will not write one by accident, so the rating stays Minor. The arithmetic form is the least contrived, but it still needs a bare `X` line after the `gh pr create`, and that line fails in bash.

**Reproduction Steps:**
1. In a repo with no record, pipe `x=$((1<<X))⏎gh pr create --fill⏎X`, as a Bash event, into `python hooks/pr_qa_gate.py`.
2. Expected: deny, "missing verdict". Actual: allow.

**Recommended Fix:**
Find `<<` only outside quotes, before a `#` comment, and outside `$((…))` / `((…))`. After a body ends, rescan the rest of the operator's line for further `<<` operators, and take their bodies in order. The first finding and this one are in the same class ("the gate sees a heredoc that bash does not, or misses one bash sees"), so fixing them together would let one small tokenizer replace both regexes. If that is too much for PR A, list these shapes as known gaps in `hooks.md`.

---

### [INFO] Cost of `cwd_changed` being command-wide (carried)

**Category:** Bug / Documentation
**Confidence:** [INFERRED] (code unchanged in this range; the probes were verified at 958dd9f)

**Status:** Open, unchanged. This range touches only `hooks/shell_text.py`, and not `mentions_chdir` or `changes_directory`. The one-sentence `hooks.md` note is still the recommendation.

### [INFO] Heredoc-on-segment edges (carried)

**Category:** Bug / Maintainability
**Confidence:** [VERIFIED]

**Status:** Open. Re-probed at d500044:
- **`<<-` tab-indented override.** `gh pr create --title t --body-file - <<-'EOF'⏎⇥Summary⏎⇥QA-Override: <30 chars>⏎⇥EOF` denies. Bash strips the tab from the body, but `find_override` does not. The same command with the override at column 0 allows, logged. The terminator half of `<<-` is now correct. Strip tabs from `<<-` bodies too, before `find_override`.
- The other edges (`gh pr create --fill <<'EOF'` counting, and `bash <<'EOF'`) are unchanged. `hooks.md:193` still reads ``heredoc fed to another command, or inside a `bash -c '…'` / `xargs` string is not an``.

### [INFO] Contrived wrong-cwd shapes (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged in this range)

**Status:** Open, unchanged (`env -vC`, a function wrapping `cd`).

### [INFO] Broad directory-word detection (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged in this range)

**Status:** Open, unchanged.

### [INFO] `--body-file "$TMPDIR/…"` / `$env:TEMP\…` not expanded (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged in this range)

**Status:** Open, unchanged. It fails closed.

### [INFO] Dead `event_cwd`; eager imports; short override before verdict; D11 nudge; private helpers (carried)

**Category:** Bug / Maintainability
**Confidence:** [INFERRED] (code unchanged in this range)

**Status:** Open, unchanged. `hooks/pr_qa_gate.py` is not in this range.

---

## Prior Findings Status

| Prior finding | Status | Evidence at d500044 |
|---|---|---|
| [MINOR] Widened terminator ends a body where bash does not | **Fixed for every named probe.** Two residual forms remain open, and both are pre-existing (first finding) | `shell_text.py:128` requires blanks and then `)` or the end of the line, and `:134` `text = raw.lstrip("\t") if tabs else raw`. In `B`: `EOF; <<X`, `EOF; cat <<'Y'`, `EOF; gh pr create --body-file - <<'Y'` → DENY, nothing logged. `EOF foo`, `PR A adds…` (delimiter `PR`) and `  EOF` under `<<` → ALLOW, override logged. Covered by `HeredocTerminatorMatchesBashTest` |
| `EOF)"` / `EOF)" --base main` still allow | Pass | Both ALLOW in `B`, logged. `EOF )"` (blank before the paren) also ALLOWs, which matches bash |
| `<<<` here-string false ALLOW (named by the caller) | **Fixed** | `shell_text.py:19` adds `(?<!<)` / `(?!<)`. `cat <<< "EOF" > out⏎gh pr create --fill⏎EOF` and `cat <<<EOF …` → DENY at HEAD (ALLOW at 24a31cf). A here-string override → DENY, not a PR-fed source. Covered by `HereStringIsNotAHeredocTest` |
| [MINOR] Quoted / commented `<<EOF` taken as a heredoc | Open, widened (arithmetic, same-line second heredoc) | Second finding |
| [INFO] `cwd_changed` command-wide | Open | Carried Info |
| [INFO] Heredoc-on-segment edges | Open | Carried Info (`<<-` body tab-strip still a false deny) |
| [INFO] Contrived wrong-cwd shapes | Open | Carried Info |
| [INFO] Directory-word detection | Open | Carried Info |
| [INFO] `$TMPDIR` body-file | Open | Carried Info |
| [INFO] Dead `event_cwd` and earlier items | Open | Carried Info |

The prior report had no Critical or Major findings.

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Canonical crew form `--body "$(cat <<'EOF' … EOF⏎)"` | Pass | From `A` with no override, and with a `cd <abs A> &&` prefix plus `--base main` → ALLOW. From `B` with an override, and a body that has `it's done; cd docs` → ALLOW, logged. Body lines `EOFs are fine` and `EOF: note` stay in the body. A space-indented closing `  )"` → ALLOW |
| `<<-` terminator | Pass | A `⇥EOF` terminator ends `<<-` (ALLOW, logged). It does not end `<<`: the override after `⇥EOF` still counts. A comsub `<<-` with `⇥EOF⏎⇥)"` and an override at column 0 → ALLOW |
| CRLF | Pass | The comsub form and the `--body-file -` form with `\r\n` throughout → ALLOW, logged. Git Bash also ends a heredoc at `EOF\r` (checked with a mixed-ending probe), so `\r?` matches the platform shell |
| Other delimiter spellings | Pass | `<<EOF`, `<<"EOF"`, `-<<'EOF'` (no space), `<< 'EOF'` → ALLOW, logged |
| Arithmetic `<<` with no matching line | Pass | `x=$((1<<n)); gh pr create --body-file - <<'EOF'…` → ALLOW, logged (the later real heredoc is still found). `x=$((1<<n)) && gh pr create --fill` → ALLOW from `A`, DENY from `B` |
| Heredoc terminator matches bash | Warning | First finding: trailing blanks and a top-level `EOF)` (pre-existing) |
| Hooks-sibling module identity (memory `hooks-siblings-are-two-module-objects.md`) | Pass | The new tests patch nothing and go through the shared fixture |
| Tests and lint | Pass | `python -m unittest discover -s tests -p "test_pr_*.py"`: 312 OK. `ruff check` on the three hooks and the changed test file: all checks passed. Module sizes: `shell_text.py` 349, `pr_command_parse.py` 374, `pr_qa_gate.py` 288 (all under the 400 tripwire) |

## Recommendations

1. Drop the blanks from the end-of-line terminator alternative (`\r?$`), and add the trailing-blank probes as tests. This is a one-line fix that closes the first finding's main form.
2. Decide on a top-level `EOF)`: either track whether the operator is inside an open `$(`, or document it as a known gap.
3. Replace `_HEREDOC` with a small quote-, comment- and arithmetic-aware scan that also handles stacked heredocs (second finding), or document those shapes in `hooks.md`.
4. Strip tabs from `<<-` bodies before `find_override` (carried Info).
5. Clear the other carried Infos when convenient.

## Files Reviewed

- `git diff 24a31cf..d500044` (`hooks/shell_text.py`, `tests/test_pr_qa_gate_runner_cd_and_heredoc_terminator.py`)
- `hooks/shell_text.py` (`_HEREDOC`, `take_heredocs`) at d500044
- `hooks/` and `tests/` at 24a31cf, extracted with `git archive` into a `mktemp -d` scratch directory, for side-by-side probes
- `tests/_pr_qa_gate_fixture.py` (`bash`, `run_gate`, `override_lines`)
- `docs_site/docs/hooks.md` (heredoc sections near lines 189-193 and 287-290)
- `docs/reports/2026-12-25-1321-post-build-qa-gate-rereview-4.md` (the prior report), `docs/reports/2026-12-25-1236-post-build-qa-gate-rereview-3.md` (the original `<<-` Info), and `agents/reviewer.md` (the worktree charter, re-review mode)
- `~/.claude/memory/repo/nescio-ai/` (`hooks-siblings-are-two-module-objects.md`; there is no heredoc-specific note)
- Live probes: about 45 commands through `gate.evaluate` at HEAD, and 14 at 24a31cf, in the fixture's scratch layout. Also nine Git Bash 5.2.37 runs, to check terminator, comsub, arithmetic, CR and stacked-heredoc behaviour
