# QA Audit Report: Post-build QA, PR A (third re-review: cwd allowlist and PR-fed override sources)

**Date:** 2026-12-25
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-25-1207-post-build-qa-gate-rereview-2.md`. Commits `c6b74ae..6ccaea8` on `claude/qa-agent-playtesting-design-7929b2`: bc8a113 (tests), 96f73f9 (fix), 6ccaea8 (docs). Every finding in the prior report is covered too. Checked against the user decisions in the discovery brief, including this wave's class-level fixes: (A) the cwd allowlist plus the `cwd_changed` non-repo exemption, and (B) overrides read only from what feeds the PR.
**Commit:** 6ccaea8ed742fe9864dc3301ce648753816b25cc
**Tree:** 25ad93458f87a9d63507719b02a3c00d5e2df870
**Verdict:** PASS_WITH_FINDINGS — three Minor findings, no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 3 Minor | 5 Info

## Executive Summary

Both class-level fixes work on the shapes they target. All three prior Minors are fixed:
- Every command from the prior report now denies.
- The multi-line padding, the `bash -c` override and the `git commit -m` override no longer count.
- Ordinary orchestrator commands still allow: `--body-file <path>` from the repo root, `--body-file /tmp/…`, and `--body "$(cat <<'EOF' … EOF⏎)"` with flags after it.

All 280 tests in the six gate suites pass, and ruff is clean.

Three gaps remain:
1. **`cwd_changed` is only consulted when the cwd is not a repository.** A `cd` inside `bash -c` / `sh -c` / `eval` / `xargs sh -c` / `pwsh -c` / `cmd /c`, or in any command the parser cannot read, is still evaluated against the session cwd. When that cwd is a repository with a passing verdict, `bash -c 'cd ../other && gh pr create --fill'` allows, and the PR opens in a repository with no verdict. This is the exact shape the brief asked about.
2. **A regression from fix (B).** A heredoc whose terminator shares a line with the closing `)"` (`… EOF)"`, which bash 5.2 accepts) makes the command unparseable. Its valid override used to count, because the raw text was searched, and now it denies.
3. **Heredoc detection ignores quotes and comments.** `--title "a <<EOF"` or `# <<EOF`, followed by a `QA-Override:` line, counts as the PR's override, even though bash never feeds that text to `gh`.

## Findings

### [MINOR] A `cd` inside a runner string, or in an unparseable command, is evaluated against the session repository

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:220-230`, `hooks/pr_qa_gate.py:222-224`, `hooks/pr_qa_gate.py:246-248`, `docs_site/docs/hooks.md:245`
**Confidence:** [VERIFIED]
**Status:** New. This is the brief's first question ("session cwd is a recorded repo and the command really runs in a different repo, e.g. `bash -c 'cd /other && gh pr create'`"). The prior report's root-cause fix covered only the non-repo sink.

**Description:**
For a runner segment, `mentions_chdir` correctly sets `moves`, so the request carries `cwd_changed=True`. But only `wrapper_chdir` (`env -C`, `sudo -D`) turns the request's own cwd into `UNKNOWN_CWD`. The backstop request from `_hides_pr_create` is built at the tracked cwd, which is the session cwd because the `cd` sits inside the runner's quoted string. `_check` reads `cwd_changed` only in the `store is None` branch. So when the session cwd is a repository, the gate evaluates that repository's HEAD.

The ParseError path has the same gap. `evaluate` builds the unparsed request at the event cwd. It sets `cwd_changed` from the raw text, but a repository cwd never reaches the branch that reads it.

The docs promise that any form the tracker does not follow "fails closed" (`hooks.md:245`). A `cd` inside `bash -c '…'` is such a form.

**Evidence:**
At 6ccaea8:
- `hooks/pr_command_parse.py:220`: `moves = moves or mentions_chdir(words, idx)`
- `hooks/pr_command_parse.py:222`: `at = UNKNOWN_CWD if wrapper_chdir(words, idx) else cwd`
- `hooks/pr_command_parse.py:230`: `req = PrRequest(KIND_UNPARSED, at)`
- `hooks/pr_qa_gate.py:222-224`: `if store is None:` / `if req.cwd_changed:  # the exemption is for commands that never change directory` / `return _unknown_cwd_deny()`
- `hooks/pr_qa_gate.py:246`: `reqs = [PrRequest(kind="unparsed", cwd=cwd if isinstance(cwd, str) and cwd`
- `docs_site/docs/hooks.md:245`: `Anything else fails closed, because the command text does not reveal where it goes:`

Probes ran through `gate.evaluate` in a scratch layout under `%LOCALAPPDATA%\Temp`: `parent/` (not a repo) contains `A` (a repo with a PASS record for HEAD) and `B` (a repo with no record). The session cwd is `A`. The parsed request is shown as (kind, cwd, cwd_changed):
```
bash -c 'cd ../B && gh pr create --fill'              ('unparsed','A',True)  ALLOW
sh -c "cd <parent>/B; gh pr create --fill"            ('unparsed','A',True)  ALLOW
eval "cd ../B && gh pr create --fill"                 ('unparsed','A',True)  ALLOW
nice bash -c 'cd ../B && gh pr create --fill'         ('unparsed','A',True)  ALLOW
echo ../B | xargs -I{} sh -c 'cd {} && gh pr create --fill'         ALLOW
PowerShell: pwsh -c "cd ../B; gh pr create --fill"                  ALLOW
PowerShell: cmd /c "cd /d ..\B && gh pr create --fill"              ALLOW
cd ../B && gh pr create --title x --body "$(cat <<'EOF'⏎Done.⏎EOF)"  ParseError -> ALLOW
cd ../B && gh pr create --title "x --fill                            ParseError -> ALLOW
controls: cd ../B && gh pr create --fill  -> DENY missing verdict (B)
          sudo -D ../B gh … / env -C ../B gh …  -> DENY could not tell which repository
```

**Impact:**
A PR opens in repository B with no verdict. This needs two conditions:
- The session cwd is a different repository, and its HEAD has a passing record or a docs-only delta.
- The agent wraps the `cd` in a runner, or writes a command the parser cannot read.

Agents seldom wrap `gh` in `bash -c` in the Bash tool, which is why this is Minor and consistent with how earlier wrong-cwd shapes were rated. But it contradicts this wave's contract (A), "everything else → unknown". The parser already knows the segment changes directory, and the gate drops that fact.

**Reproduction Steps:**
1. Set up repo `A` with a PASS record for HEAD, and a sibling repo `B` with none.
2. Pipe `{"tool_name":"Bash","cwd":"<A>","tool_input":{"command":"bash -c 'cd ../B && gh pr create --fill'"}}` into `python hooks/pr_qa_gate.py`.
3. Expected: deny ("could not tell which repository"). Actual: no output (allow).

**Recommended Fix:**
In `_check`, treat `req.kind == KIND_UNPARSED and req.cwd_changed` as an unknown cwd: allow with a valid override (unlogged), otherwise `_unknown_cwd_deny()`. For a runner segment this matches what `mentions_chdir` already computed. For the ParseError path, `changes_directory` is generous, so the cost is a few extra denies on commands that are already unparseable.

Add these to the tests: `bash -c 'cd ../B && gh pr create'` and the ParseError form `cd ../B && gh pr create --title "x`, both from a recorded repo.

---

### [MINOR] Regression: a heredoc whose terminator shares a line with `)"` makes the command unparseable, and its override no longer counts

**Category:** Regression
**File(s):** `hooks/shell_text.py:120`, `hooks/shell_text.py:125-136`, `hooks/pr_qa_gate.py:86-88`
**Confidence:** [VERIFIED]
**Status:** New. This is a side effect of 96f73f9, which stopped searching the raw command.

**Description:**
The terminator regex accepts `EOF)"` as the delimiter line. Bash 5.2 does too: it warns "here-document … delimited by end-of-file", then closes the substitution and runs. But `take_heredocs` resumes at the end of that line (`pos = end`), so the `)"` after `EOF` is dropped. The remaining text has an unbalanced `"`, `_split_segments` fails, and the parser raises `ParseError`. The heredoc body was already captured in `bodies`, but the ParseError request has no `heredoc_text`.

Before 96f73f9, `_override` also searched the raw command, so the override still counted. Now nothing is searched, and the gate denies with "missing verdict". Without an override nothing changes. The command was unparseable before this wave too.

**Evidence:**
- `hooks/shell_text.py:120` (6ccaea8): `delim = re.compile(re.escape(m.group(2)) + r"[\s)\"']*$")`
- `hooks/shell_text.py:136` (6ccaea8): `pos = end`
- `hooks/pr_qa_gate.py:86` (6ccaea8): `found = [r for r in (find_override(req.body_text), find_override(req.body_file_text),`
- `hooks/pr_qa_gate.py` at c6b74ae: `found = [r for r in (find_override(raw), find_override(req.body_text),`

I ran the same probe against both refs (repo `B`, no record):
```
gh pr create --title "Fix" --body "$(cat <<'EOF'⏎## Summary⏎⏎QA-Override: user said ship it now please⏎EOF)"
    c6b74ae: ParseError -> ALLOW        6ccaea8: ParseError -> DENY missing verdict
```
Real Git Bash 5.2.37: `x="$(cat <<'EOF'⏎hello⏎EOF)"; echo "[$x]"` prints `[hello]` with a warning.

**Impact:**
A user-sanctioned override in a common variant of the agent PR idiom now denies. The deny message names a missing verdict, not the parse problem, so the agent cannot tell why. The workaround is to put `)"` on its own line, which is the canonical form and is tested.

**Reproduction Steps:**
1. In a repo with no record, run the command above through the hook.
2. Expected: allow, with the override logged. Actual: deny, "missing verdict".

**Recommended Fix:**
In `take_heredocs`, keep the characters after the delimiter on the terminator line. Resume at the end of the delimiter word, not at `line_end`, so `)"` stays in the text and the quotes balance. Add the `EOF)"` form to `PrFedOverrideSourcesTest`.

---

### [MINOR] A quoted or commented `<<EOF` is taken as a heredoc on the PR command, so text bash never feeds to `gh` counts as the override

**Category:** Bug
**File(s):** `hooks/shell_text.py:18`, `hooks/shell_text.py:113-135`, `docs_site/docs/hooks.md:189`
**Confidence:** [VERIFIED]
**Status:** New. Heredoc detection has always ignored quotes. Fix (B) turned that into override attribution.

**Description:**
`_HEREDOC` is searched on the raw text with no quote or comment awareness. In `gh pr create --title "a <<EOF" --fill`, followed by a `QA-Override: …` line and an `EOF` line, the `<<EOF` inside the title is read as a heredoc. Its "body" is attached to the `gh` segment and becomes `heredoc_text`. In bash the title is literal. The next line runs as a separate command (`QA-Override:: command not found`), and the PR body has no override. The same happens with a trailing comment, `gh pr create --fill # <<EOF`.

The override is logged, so it does not pass unseen. But the PR body does not carry it, which breaks fix (B)'s premise that the override is read from what feeds the PR. The docs say a heredoc counts when it is "attached to the PR command itself".

**Evidence:**
- `hooks/shell_text.py:18` (6ccaea8): `_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")`
- `hooks/shell_text.py:135` (6ccaea8): `out.append(f"{command[pos:m.end()]} \x01HD{len(bodies) - 1}\x01{command[m.end():eol]}")`
- `docs_site/docs/hooks.md:189`: `heredoc (PowerShell here-string) attached to the PR command itself, as in`

Probes in repo `B` (no record):
```
gh pr create --title "a <<EOF" --fill⏎QA-Override: user said ship it now please⏎EOF   ALLOW (heredoc_text set)
gh pr create --title 'see <<EOF' --fill⏎QA-Override: …⏎EOF                            ALLOW
gh pr create --fill # <<EOF⏎QA-Override: …⏎EOF                                        ALLOW
```
The `\x01` strip still holds, so the internal `\x01HD<n>\x01` marker itself cannot be forged.

**Impact:**
Low. An agent still has to write the `QA-Override:` line itself, and the override is logged. But an override can be accepted for a PR whose body does not contain it. The same text-only detection also has the opposite effect: it can blank real command lines after a quoted `<<EOF` (pre-existing).

**Reproduction Steps:**
1. In a repo with no record, run the first command above through the hook.
2. Expected: deny, "missing verdict". Actual: allow, with the override logged.

**Recommended Fix:**
Find heredoc operators only outside quotes and before any `#` comment. `mark_scopes` already tracks quote state, and the same scan could find `<<`. Add the three probes above to `NonPrOverrideSourcesTest`.

---

### [INFO] A heredoc attached to the PR segment counts even when it does not feed the body; the `<<-` and `bash -c` heredoc edges

**Category:** Bug / Documentation
**File(s):** `hooks/pr_command_parse.py:206`, `hooks/pr_command_parse.py:234`, `docs_site/docs/hooks.md:192`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
These edges follow from attaching heredocs by segment:
- **Heredocs that do not feed the body.** `gh pr create --fill <<'EOF'`, with an override line, allows. gh does not read stdin without `--body-file -`. This follows the user decision ("heredocs on the PR command's own segment"), but the override is not in the PR. `xargs gh pr create --title <<'EOF'` puts the override into the title, and it still counts.
- **A heredoc inside a `bash -c` / `eval` string.** `bash -c 'gh pr create --body-file - <<EOF⏎QA-Override: …⏎EOF⏎'` allows. The text really does feed the PR, but `hooks.md:192` says an override "inside a `bash -c '…'` / `xargs` string is not an override".
- **`<<-` heredocs.** Bash strips leading tabs from the body, and the gate does not. A tab-indented `⏎<TAB>QA-Override: …` is read as indented code and denies. This is a rare false deny.
- **A heredoc fed to a shell is not scanned** (pre-existing). `bash <<'EOF'⏎gh pr create --fill⏎EOF` parses to `[]` and allows. This is the same class as the documented `echo "gh pr create" | bash` gap, but it is not listed.

**Evidence:**
- `hooks/pr_command_parse.py:206`: `fed = [bodies[int(n)] for n in HEREDOC_MARK.findall(seg)]  # heredocs of this command`
- `docs_site/docs/hooks.md:192`: `` heredoc fed to another command, or inside a `bash -c '…'` / `xargs` string is not an ``

**Recommended Fix:**
- Add the `bash -c` heredoc and the heredoc-to-shell cases to the docs, either under the override rules or under Known gaps.
- Optionally, count a heredoc on a `gh pr create` segment only when it has `--body-file -` / `-F -`.
- Strip leading tabs from `<<-` bodies before `find_override`.

---

### [INFO] Contrived shapes that still give a real but wrong cwd

**Category:** Bug
**File(s):** `hooks/shell_text.py:305-317`, `hooks/shell_text.py:205-229`
**Confidence:** [VERIFIED] (probes); [INFERRED] for an exported `CDPATH`
**Status:** New

**Description:**
From a recorded repo `A`, these shapes allow while gh runs in `B`:
- **Combined wrapper flags.** `env -vC ../B gh pr create` and `env -iC ../B …` allow. `wrapper_chdir` checks `w.startswith("-C")`, and `command_word` stops at `../B`, so the backstop request is built at `A`.
- **A function defined with `function`.** `function f { cd ../B; }; f; gh pr create --fill` allows. The `f() { … }` form is tracked, because the `cd` is read where the function is defined.
- **`CDPATH`.** `CDPATH=.. cd B && gh pr create` allows. The tracker reads `cd B` as a failed `cd` and stays in `A`. [INFERRED] The same applies when `CDPATH` is exported by the user's shell profile.

All three are rarer than the shapes fixed this wave.

**Evidence:**
- `hooks/shell_text.py:313`: `elif wrapper == "env" and (w.startswith("-C") or w.startswith("--chdir")):`
- Probe results: `('unparsed','A',False)` → ALLOW for `env -vC`, and `('gh_pr_create','A',True)` → ALLOW for the `function` and `CDPATH` forms.

**Recommended Fix:**
- Treat an env-assignment prefix on a cd word as unknown.
- Match a `C` / `D` anywhere in a combined short-flag group for `env` / `sudo`.
- The first finding's fix does not cover `env -vC` on its own: the probe shows `cwd_changed=False`, because `wrapper_chdir` misses the combined flag. Fix the flag match first.

---

### [INFO] Directory-word detection is broad enough to cause rare false denies

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:231-232`, `hooks/shell_text.py:296-302`, `hooks/shell_text.py:320-326`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
- **PowerShell.** Any non-INERT command with a bare word that equals a cd name makes the cwd unknown. INERT holds bash names only, so `Write-Host` and `Write-Output` are not in it. `Write-Host 'cd'; gh pr create --fill` from a recorded repo denies with "could not tell which repository". `git commit -m "cd"` would do the same.
- **Bash.** `mentions_chdir` does not skip INERT commands. `echo cd; gh pr create -R o/r …` from a non-repo folder denies.

Both cases need a standalone word, so prose such as `"next: cd"` or `--title "cd fix"` is not affected.

**Evidence:**
- `hooks/pr_command_parse.py:231`: `elif powershell and prog(words[idx]) not in INERT and has_dir_word(words):`
- `hooks/shell_text.py:297`: `return word.lower().strip("({@$&)};") in CD_PS`

**Recommended Fix:**
- Add `write-host`, `write-output` and `write-verbose` to INERT.
- In PowerShell, look only at words that start a `(`, `{` or `@(` group, not at every argument.

---

### [INFO] A `--body-file` path that uses `$TMPDIR` or `$env:TEMP` is not expanded, so its override is not read

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:273-284`
**Confidence:** [VERIFIED]
**Status:** New. This predates the range, but it is relevant to the orchestrator idiom.

**Description:**
`agents/orchestrator.md:820` tells the agent to write the body "to a temp file outside the repo and open it with `gh pr create --body-file <tmpfile>`". These forms are read: `/tmp/…` (translated) and absolute native paths. These are not: `"$TMPDIR/pr.md"` (Bash) and `$env:TEMP\pr.md` (PowerShell). The literal text is opened, the open fails, and an override in the file is missed. This fails closed, with a "missing verdict" deny.

**Evidence:**
- `hooks/pr_command_parse.py:276`: `path = native_path(os.path.expanduser(path))`
- Probes: `--body-file /tmp/<scratch>/tmp-ovr.md` → ALLOW, but `--body-file "$TMPDIR/<scratch>/tmp-ovr.md"` and PowerShell `--body-file $env:TEMP\<scratch>\tmp-ovr.md` → DENY missing verdict.

**Recommended Fix:**
Either document that the body-file path must be literal, or expand `$TMPDIR` / `$TEMP` / `$env:TEMP` from the hook's own environment.

---

### [INFO] Prior Info items: the message is fixed; the dead parameter and earlier items are still open

**Category:** Maintainability / Performance
**File(s):** `hooks/shell_text.py:232`, `hooks/pr_qa_gate.py:37-39`, `hooks/pr_qa_gate.py:200`, `scripts/record_qa_verdict.py:105`
**Confidence:** [VERIFIED]
**Status:** Open (partly fixed)

**Description:**
- **The deny message is fixed.** It now names a bare `cd`, a glob and `env -C`. `hooks/pr_qa_gate.py:191`: ``"`pushd` forms the gate cannot follow (a variable, a glob, `cd -`, a bare "``
- **`event_cwd` is still dead in `_resolve`.** It is still threaded through `chdir` and `track_dir`. `hooks/shell_text.py:232`: `def _resolve(cwd: str, event_cwd: str, args: list[str], powershell: bool,`
- **The earlier items are unchanged:**
  - eager imports (`hooks/pr_qa_gate.py:38`: `ParseError, PrRequest, changes_directory, find_override, is_candidate, parse,`);
  - a short override denies before the verdict is read (`hooks/pr_qa_gate.py:200`: `if short is not None and not reason:`);
  - the D11 one-line nudge;
  - private store helpers used across modules.

**Recommended Fix:**
Drop `event_cwd`. The rest is as in the prior reports.

---

## Prior Findings Status

| Prior finding | Status | Evidence at 6ccaea8 |
|---|---|---|
| [MINOR] Multi-line inline `--body` pads a short reason; multi-line `bash -c` and `git commit -m` overrides count | **Fixed** | `pr_qa_gate.py:86-88` reads only `body_text`, `body_file_text`, `heredoc_text`. Probes: `--body "line⏎⏎QA-Override: yes" --base main` → too short (3 chars); `git commit -m "msg⏎⏎QA-Override: …" && gh pr create` → missing verdict; `bash -c 'gh pr create --body "x⏎QA-Override: …"'` → deny; `MultilineBodyPaddingTest`, `NonPrOverrideSourcesTest` pass |
| [MINOR] PowerShell `Set-Location (…)`, `(cd x)`, `-StackName`, bare `Push-Location` give a wrong cwd | **Fixed** | `shell_text.py:64` `_UNREADABLE_TARGET = re.compile(r"[$`(){*?\[]")`; `:221` rejects flags; `pr_command_parse.py:231-232`. All five prior commands from a non-repo `parent` → DENY "could not tell which repository" |
| [MINOR] Bash `env -C`, glob, `cd ~-`, `pushd -n` give a wrong cwd | **Fixed** | `pr_command_parse.py:222` `at = UNKNOWN_CWD if wrapper_chdir(words, idx) else cwd`; `shell_text.py:227` the `~` rule; `:286-289` `pushd` flags → unknown. All five prior commands → DENY. The non-repo exemption now needs `not cwd_changed` (`pr_qa_gate.py:223`). Remaining wrong-cwd shapes are in the first finding and the second Info |
| [INFO] A relative `--body-file` under an unknown cwd is read against the sentinel | **Fixed** | `pr_command_parse.py:277-278` `if cwd == UNKNOWN_CWD and not (os.path.isabs(path) or path.startswith("/")):` / `return None`; documented at `hooks.md:256-258`; `BodyFileUnderUnknownCwdTest` |
| [INFO] Dead `event_cwd`; stale deny message | Message **Fixed**; parameter **Open** | last Info |
| [INFO] Eager imports; short override before verdict; D11 nudge; private helpers | Open | last Info |

The prior report had no Critical or Major findings.

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Decision (A) | The tracker follows only literal `cd [-L\|-P]` / `pushd` / `Set-Location [-Path\|-LiteralPath]` forms; everything else → unknown | Partial | `_single_target` (`shell_text.py:205-229`) is a true allowlist for a cd that is the command word. A `cd` inside a runner string, or in an unparseable command, is not made unknown (first finding) |
| Decision (A) | The non-repo exemption applies only when the command never changes directory | Met | `pr_qa_gate.py:223-224`; `NonRepoBackstopTest`; probe `cd plain && gh pr create -R o/r …` → DENY |
| Decision (B) | Overrides only from parsed `--body`, `--body-file`, heredocs on the PR segment or in its `--body "$(cat <<…)"`; never the raw command | Met, with edges | `pr_qa_gate.py:86-88`; `pr_command_parse.py:206`, `:234`. A quoted or commented `<<EOF` is a false heredoc (third finding); `EOF)"` regression (second finding) |
| Decision (B), known gaps | `cat <<EOF \| gh … --body-file -`, `cat > f <<EOF` then `--body-file f`, and a PS here-string via a variable deny | Met | Probes: all three → DENY missing verdict; documented at `hooks.md:281-286` |
| Earlier decisions | `$VAR` / backtick / `cd -` / bare `cd` / untracked `popd` → unknown; valid override + unknown cwd allows unlogged; indented-code overrides ignored; FAIL blocks; drafts gated | Met (unchanged or re-verified) | `UnknownCwdTest`, `test_unknown_cwd_with_a_valid_override_allows_unlogged`; probe `cd "$(git rev-parse --show-toplevel)" && gh …` → unknown deny (by design) |
| A3 | Parser and helpers under 400 lines | Met | `pr_command_parse.py` 374, `shell_text.py` 336, `pr_qa_gate.py` 284 |
| A9 | Docs cover the allowlist, the override sources and the non-repo exemption | Met, apart from the `bash -c` wording (first finding, first Info) | `hooks.md:184-197`, `:220-258`, `:272-290` |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Ordinary orchestrator / agent PR commands (no false denies) | Pass | From recorded repo `A`, all of these → ALLOW: `--title … --body-file body.md`; `--body "$(cat <<'EOF'⏎…it's…⏎EOF⏎)"`; `git push -u origin feature && gh pr create …`; `cd <abs A> && gh …` (native, `/c/…`, PowerShell backslash, `-LiteralPath '…'`); `cd . &&`; `cd ~ && cd <abs> &&`; `cd A 2>&1 / > /dev/null / &>/dev/null / \|\| true` from the parent. From repo `B` (no record), an override via `--body-file ovr.md`, `.sisyphus/pr-body.md`, `/tmp/…`, `--body-file - <<'EOF'` (also with flags after it) and the canonical `--body "$(cat <<'EOF' … EOF⏎)" --base main` → ALLOW, logged |
| Heredoc attribution to the PR | Pass, with the third finding | Heredocs on `cat`, `git commit -F -`, and `cat <<EOF; gh …`, plus a second heredoc after `gh … <<'A' && cat <<'B2'`, are not attributed. The first heredoc on a multi-heredoc line is attributed correctly. The `\x01` strip (`pr_command_parse.py:184`) makes the `\x01HD<n>\x01` marker unforgeable |
| `\|` / `&` cwd tracking | Warning (documented Known gap) | `cd ../B \| gh …` and `cd ../B & gh …` evaluate `B`, while bash runs `gh` in the session cwd (`hooks.md:275-276`) |
| `UNKNOWN_CWD` never reaches git, the overrides log or the filesystem | Pass | `pr_qa_gate.py:202-207`; `pr_command_parse.py:277-278` |
| Override log contents | Pass | Only the reason line is logged (`test_multiline_body_with_a_valid_reason_logs_only_the_reason`, `test_body_heredoc_with_flags_after_logs_only_the_reason`) |
| Hooks-sibling module identity (memory `hooks-siblings-are-two-module-objects.md`) | Pass | The new tests patch nothing; they import as the shared fixture does |
| Test suites and lint | Pass | `test_pr_qa_gate_cwd_allowlist_and_override_source` 32, `…cwd_and_inline_override` 27, `test_pr_command_parse` 87, `test_pr_qa_gate_hardening` 45, `test_pr_qa_gate` 59, `test_pr_qa_gate_bodies` 30: 280 OK. The full discover run gave 351 OK. `ruff check` on the three hooks: all checks passed |

## Recommendations

1. Make `KIND_UNPARSED` with `cwd_changed` an unknown cwd in `_check` (first finding). It is a one-line change that closes the runner and ParseError wrong-repo cases, and it finishes the class fix for (A).
2. Keep the text after the delimiter on a heredoc terminator line, so `EOF)"` parses (second finding).
3. Find heredoc operators only outside quotes and comments (third finding).
4. Fix the docs for the `bash -c` heredoc and the heredoc-to-shell edges, and add `Write-Host` / `Write-Output` to INERT (Infos).
5. Drop the dead `event_cwd` parameter.

## Files Reviewed

- `git diff c6b74ae..6ccaea8` for all five touched files
- `hooks/shell_text.py`, `hooks/pr_command_parse.py`, `hooks/pr_qa_gate.py` (in full, at 6ccaea8); `hooks/pr_qa_gate.py` and `hooks/shell_text.py` at c6b74ae (extracted to scratch with `git archive` for side-by-side probes)
- `tests/test_pr_qa_gate_cwd_allowlist_and_override_source.py`, `tests/_pr_qa_gate_fixture.py`
- `docs_site/docs/hooks.md:158-290`, `agents/orchestrator.md:812-826`, `commands/harvest-memory.md:330-350`
- `docs/reports/2026-12-25-1207-post-build-qa-gate-rereview-2.md` (prior report), `agents/reviewer.md` (worktree charter)
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`, `hooks-siblings-are-two-module-objects.md`
- Live probes: about 150 commands through `gate.evaluate` and `hooks/pr_qa_gate.py` in a `mktemp -d` scratch layout under `%LOCALAPPDATA%\Temp`, plus real Git Bash 5.2.37 runs to confirm heredoc-terminator behaviour
