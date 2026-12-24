# QA Audit Report: Post-build QA, PR A (mandatory pre-PR QA gate)

**Date:** 2026-12-24
**Auditor:** Reviewer
**Scope:** `git diff origin/main...HEAD` (merge-base 89f7f49 to 811e64c) on branch `claude/qa-agent-playtesting-design-7929b2`, audited against `.sisyphus/plans/post-build-qa.md` tasks A2–A10 and TA1–TA6. PR B (zeuxis) is out of scope.
**Commit:** 811e64c241aa2f051fef702bd91587113ff96917
**Tree:** f46806aacc5096a52041ee2aab77024e04e983c4
**Verdict:** PASS_WITH_FINDINGS — five Minor findings, no Critical or Major
**Severity Summary:** 0 Critical | 0 Major | 5 Minor | 4 Info

## Executive Summary

PR A delivers every planned item. The store, parser, recorder, gate, installer wiring, override nudge, charter changes, docs and all 38 TA3 fixture rows are present, and the new tests pass (211 run, plus 77 more via `discover` for the gate fixtures). Ruff is clean on the changed files. The verdict, record and integrity logic is correct as far as I traced it. The findings sit at the detection edge, where the gate allows without anyone noticing:
- ordinary shell syntax (`if gh pr create`, `{ …; }`, `! gh pr create`) and gh's built-in `gh pr new` alias are allowed, and neither is documented;
- a `cd` into a directory that does not exist makes the gate treat the PR as "not in a repo";
- on Windows, `--body-file /tmp/x` is read from a different file than the one gh reads;
- a prose mention of `QA-Override: <reason>` counts as a real override.

None of these breaks the main orchestrator path (`gh pr create --body-file …` with a recorded verdict). All of them fit the plan's "guardrail, not a security control" framing. Hence PASS_WITH_FINDINGS.

## Findings

### [MINOR] Ordinary shell syntax and the `gh pr new` alias get past the gate unseen

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:37`, `hooks/pr_command_parse.py:137-150`, `hooks/pr_command_parse.py:244`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The parser finds "the command word" by skipping `VAR=x` prefixes and the `_WRAPPERS` set. It does not skip shell reserved words (`if`, `then`, `elif`, `else`, `do`, `while`, `until`, `!`, `{`). It also does not skip a wrapper flag's *value*: in `nice -n 5`, the `5` becomes the command word. In each of these cases the prefilter matches, the parse succeeds, the parse finds no `gh` command, and `parse` returns `[]`. The gate then allows. The D5 ParseError path does not fire, because the structure parsed cleanly.

Separately, the prefilter only recognises `pr create`. gh documents `gh pr new` as an alias of it (`gh pr create --help` → `ALIASES  gh pr new`, gh 2.87.3). A quoted full path (`"…/gh.exe" pr create`, or PowerShell `& "C:\…\gh.exe" pr create`) also misses the prefilter, because the closing quote sits between `gh.exe` and `\s+`.

The hooks doc lists `bash -c`, `timeout`, `xargs` and `gh api graphql` as limitations (`docs_site/docs/hooks.md`, "Limitations"). None of the forms above is listed.

**Evidence:**
At HEAD 811e64c:
- `hooks/pr_command_parse.py:37`: `r"(?:^|[\s;&|(`'\"/\\])gh(?:\.exe)?\s+(?:pr\s+create\b|api\b[^\n]*\bpulls\b)",`
- `hooks/pr_command_parse.py:146`: `elif wrapped and w.startswith("-") and len(w) > 1:` (it skips the flag, not the flag's value)
- `hooks/pr_command_parse.py:244`: `if rest == ["pr", "create"]:`

Probe output (`parse(event) if is_candidate(event)`):
```
'if gh pr create --fill; then echo ok; fi' -> []
'{ gh pr create --fill; }' -> []
'! gh pr create --fill' -> []
'nice -n 5 gh pr create --fill' -> []
'env -u FOO gh pr create --fill' -> []
'for i in 1; do gh pr create --fill; done' -> []
'gh pr new --fill' -> NOT CANDIDATE
'"/c/Program Files/GitHub CLI/gh.exe" pr create --fill' -> NOT CANDIDATE
```

**Impact:**
An agent that writes `if ! gh pr create …; then …` to handle failure, or uses `gh pr new`, opens a PR with no verdict. No deny, override log or nudge is produced. This is exactly the "accidental skip" the gate exists to stop (Work Objective A). Unlike `bash -c` and `timeout`, nothing in the docs warns about these forms.

**Reproduction Steps:**
1. In a repo with no record for HEAD, pipe `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"if gh pr create --fill; then :; fi"}}` into `python hooks/pr_qa_gate.py`.
2. Expected: a deny JSON with "missing verdict". Actual: no output, exit 0.
3. Repeat with `gh pr new --fill`. Same result.

**Recommended Fix:**
- Accept `new` next to `create` in `_CANDIDATE`, `_FALLBACK` and `_gh`.
- Make `_command_word` skip shell reserved words.
- More robust: after the structural scan, if no request was found but any segment's token list contains the subsequence [`gh`/`gh.exe` basename, `pr`, `create`|`new`] anywhere, return an `unparsed` request so the gate fails closed (D5). A mention inside a quoted argument (TA3 rows 1–2) stays one token and is still not matched. The same check also closes the documented `timeout`/`xargs`/`nice -n` cases.
- Add the new forms to TA2 and the TA3 matrix.

---

### [MINOR] A tracked `cd` into a missing directory turns the PR into "not in a repo", so the gate allows

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:199-204`, `hooks/pr_qa_gate.py:184`, `hooks/pr_qa_gate.py:191-194`, `hooks/qa_verdict_store.py:66-68`
**Confidence:** [VERIFIED]
**Status:** New (it confirms and widens the already-logged "3 s `store_dir` timeout reads as not-a-repo" finding)

**Description:**
`_chdir` resolves the `cd` target without checking that the directory exists. In bash, `cd missing; gh pr create` fails the `cd` and then runs `gh` in the original repo. The gate evaluates the non-existent path instead:
1. `store_dir` runs `git -C <missing>`, which fails;
2. `_git` returns None;
3. `store_dir` returns None;
4. `_check` prints "not in a git repo; not gating this PR" and allows.

`store_dir` treats every git failure the same way:
- timeout (already logged);
- the `safe.directory` "dubious ownership" refusal;
- a non-existent cwd;
- a git that exits non-zero for any other reason.

All of them read as "not a repo", which is the D4 fail-open branch. The subshell cwd leak (`(cd ../other); gh pr create`, already logged) ends in the same branch when `../other` is not a repo. The docs' fail-open list names only "a working directory outside a git repository" (`docs_site/docs/hooks.md`, "Where it fails open and where it fails closed"). It does not name these cases, nor the "non-ParseError parser exception → allow" path from the hook docstring.

**Evidence:**
At HEAD 811e64c:
- `hooks/pr_command_parse.py:204`: `return os.path.normpath(os.path.join(cwd, target))`
- `hooks/qa_verdict_store.py:68`: `return proc.stdout.strip() if proc.returncode == 0 else None`
- `hooks/pr_qa_gate.py:191-194`: `if store is None:` / `print(f"pr_qa_gate: {req.cwd} is not in a git repo; not gating this PR",` / `return None`

Live run in a scratch repo with a bare origin and no record:
```
--- 1 baseline no record      -> {"hookSpecificOutput": {... "permissionDecision": "deny", ...
--- 2 cd nonexistent then ;   -> pr_qa_gate: ...\repo\zz_nonexistent is not in a git repo; not gating this PR  [rc=0]
```

**Impact:**
`cd <dir>; gh pr create` opens an unreviewed PR whenever `<dir>` is missing relative to the session's persisted cwd. This happens easily when an agent repeats a `cd subdir` it already made in an earlier call. A slow or refusing git likewise turns a fail-closed gate into an allow.

**Reproduction Steps:**
1. In a repo with no record, pipe `{"tool_name":"Bash","cwd":"<repo>","tool_input":{"command":"cd zz_nonexistent; gh pr create --fill"}}` into the hook.
2. Expected: deny (gh runs in `<repo>`). Actual: allow, with the stderr note.

**Recommended Fix:**
- In `_chdir`, return the current `cwd` unchanged when the resolved target is not an existing directory. That mirrors what the shell does on a failed `cd`.
- In `store_dir`, distinguish "not a git repository" (exit 128 with that message) from every other failure. Have the gate deny on the latter once a PR creation is positively identified, which matches D5's fail-closed rule.
- List the remaining fail-open cases in hooks.md.

---

### [MINOR] On Windows, `--body-file` paths in Git Bash form are read from the wrong file

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:253`, `hooks/pr_command_parse.py:202-203`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_read_body_file` joins the path onto the cwd with `os.path.join` and applies no MSYS translation. Under the hook's native Windows Python:
- `/tmp/body.md` resolves to `C:\tmp\body.md`;
- gh.exe receives the MSYS-converted `C:\Users\<u>\AppData\Local\Temp\body.md`;
- `/c/Users/...` resolves to `C:\c\Users\...`, which is unreadable.

`_chdir` does translate `/c/` drive prefixes (lines 202-203), but the body-file reader does not. A6 now tells the orchestrator to "write the body to a temp file outside the repo and open it with `gh pr create --body-file <tmpfile>`", so this is the documented override channel.

**Evidence:**
At HEAD 811e64c:
- `hooks/pr_command_parse.py:253`: `full = os.path.join(cwd, os.path.expanduser(path))`
- `hooks/pr_command_parse.py:203`: `target = _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", target)` (in `_chdir` only)

Probe on this machine:
- `gh pr create --body-file /tmp/body.md` returned `body_file_text='## What\n\nCorrects a factually wrong statement in `release-please.yml`…'`. That is the content of a stale `C:\tmp\body.md` dated Oct 21. `cygpath -w /tmp/body.md` prints `C:\Users\marku\AppData\Local\Temp\body.md`, which is the file gh would actually read.
- `--body-file /c/Users/x/body.md` returned `body_file_text=None`.

**Impact:**
- A legitimate, user-authorised `QA-Override:` written to a Git Bash temp path is not seen. The gate denies, so it fails closed, and the agent gets a deny that contradicts what it did.
- Conversely, a stale `C:\tmp\<name>` that contains an override line would grant an override to an unrelated PR and log it.
- The verdict path is unaffected.

**Reproduction Steps:**
1. On Windows, write a body containing `QA-Override: user said ship it without review` to `$(cygpath -m /tmp)/b.md`.
2. Run the hook with `gh pr create --body-file /tmp/b.md` in a repo with no record.
3. Expected: allow, plus one `overrides.log` line. Actual: deny ("missing verdict"), unless `C:\tmp\b.md` happens to exist.

**Recommended Fix:**
- Apply the same MSYS drive translation in `_read_body_file`.
- On `nt`, map a leading `/tmp/` to `tempfile.gettempdir()`.
- Alternatively, have the orchestrator charter require a Windows-form absolute path (`cygpath -m`) for the body file.
- Add a TA2 case for each.

---

### [MINOR] A prose mention of `QA-Override: <reason>` counts as a real override

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:44`, `hooks/pr_qa_gate.py:44`, `hooks/pr_qa_gate.py:70`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`find_override` captures the rest of the line after `QA-Override:`. `_is_placeholder` rejects a reason only when the *whole* capture, after markup is stripped, is a single `<…>` token. When a PR body or command *documents* the syntax and keeps writing on the same line, the capture passes the 15-character minimum. The gate then allows and logs a spurious override. Any PR about this gate is exposed, this PR included once the hook is installed. The raw-command search (`_override` → `find_override(raw)`) means the text can sit anywhere in the command.

**Evidence:**
At HEAD 811e64c:
- `hooks/pr_command_parse.py:44`: `_OVERRIDE = re.compile(r"QA-Override:[ \t]*([^\r\n]*)")`
- `hooks/pr_qa_gate.py:70`: `return _PLACEHOLDER.fullmatch(reason.strip(_MARKUP)) is not None`

Probe:
- `find_override("the body has \`QA-Override: <reason>\` (15+ chars, logged to overrides.log).")` returned `'<reason>\` (15+ chars, logged to overrides.log).'`.
- An end-to-end run with that text in `--body` printed nothing (allow, rc=0) and appended `{"…", "kind": "gh_pr_create", "reason": "<reason>\` (15+ chars, logged)."}` to `overrides.log`.

**Impact:**
A PR that describes the override syntax skips the QA gate and leaves a false override entry. The next session's nudge then reports it as a PR that "went out without a reviewer verdict".

**Reproduction Steps:**
1. In a repo with no record, run the hook with `gh pr create --title t --body 'The gate denies unless the body has \`QA-Override: <reason>\` (15+ chars, logged).'`.
2. Expected: deny ("missing verdict"). Actual: allow, plus one override log line.

**Recommended Fix:**
Use either rule:
- Treat a reason that *starts* with a `<…>` placeholder as no override.
- Require the line to begin with `QA-Override:`, allowing only leading whitespace or `>`, so that inline prose mentions never match.

Add a TA3 row for it.

---

### [MINOR] Already-logged parser bypasses, confirmed and ranked

**Category:** Bug
**File(s):** `hooks/pr_command_parse.py:37`, `hooks/pr_command_parse.py:137-150`, `hooks/pr_command_parse.py:260-293`
**Confidence:** [VERIFIED]
**Status:** Confirmed

**Description:**
I reproduced the already-logged bypasses at HEAD and ranked them by how likely an agent is to hit them by accident:
1. `timeout 60 gh pr create`, which is common in agent output (`[]`, allow).
2. Subshell cwd leak: `(cd ../other) ; gh pr create` is evaluated in `C:\other` while gh runs in the original repo. It allows wrongly when `../other` has a record or is not a repo (see the second finding).
3. `gh -R o/r pr create` misses the prefilter (`NOT CANDIDATE`), even though `_gh` would handle `-R`.
4. `bash -c "gh pr create"` and `echo x | xargs gh pr create` (`[]`).
5. A multiline `gh api` whose endpoint sits on a continuation line (`NOT CANDIDATE`). When `pulls` is on the first line it is caught.
6. `gh api graphql … createPullRequest` (`NOT CANDIDATE`).
7. `gh pr create --dry-run` is treated as a creation. This fails closed, so it is a false deny only.

The docs list items 1, 4 and 6 as limitations. Items 2, 3 and 5 are not documented.

**Evidence:**
- `hooks/pr_command_parse.py:37`: the `_CANDIDATE` regex quoted in the first finding requires `gh` to be followed directly by `pr create`. That is why `gh -R o/r pr create` misses.
- Probe output: `'gh -R o/r pr create --fill' -> NOT CANDIDATE`, `'timeout 60 gh pr create --fill' -> []`, `'(cd ../other) ; gh pr create --fill' -> [PrRequest(... cwd='C:\\other' ...)]`.

**Impact:**
These are the same accidental-skip class as the first finding. Item 1 is the most likely in practice.

**Reproduction Steps:**
1. Feed each command above to `parse` / `is_candidate`, or pipe it to the hook in a repo with no record.
2. Expected: deny. Actual: allow (except item 7, which denies when it should allow).

**Recommended Fix:**
- The token-subsequence fallback recommended in the first finding covers items 1 and 4.
- Allow `(?:\s+-\S+(?:\s+\S+)?)*` between `gh` and `pr` in `_CANDIDATE` to cover item 3.
- Ignore `cd` inside a parenthesised subshell segment to cover item 2.
- Document whatever stays open.

---

### [INFO] Every Bash/PowerShell call pays for imports the negative path never uses

**Category:** Performance
**File(s):** `hooks/pr_qa_gate.py:28-39`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The gate runs as its own synchronous Python process on every shell call machine-wide, alongside the check-file guard. Its imports run at module top, before the prefilter:
- `shutil`;
- `pr_command_parse`, which pulls in `dataclasses` → `inspect`, plus `shell_write_targets`;
- `qa_verdict_store`, which pulls in `subprocess` and `tempfile`.

`python -X importtime` on the non-candidate path shows these cumulative costs: `pr_command_parse` 24.9 ms (`dataclasses` 17.2 ms), `qa_verdict_store` 17.7 ms, `shutil` 16.8 ms. The gate needs only `json`, `re` and the precompiled `_CANDIDATE` regex to reject the overwhelming majority of calls. The plan's acceptance criteria (no subprocess on the negative path, one regex search) are met. This is headroom, not a defect.

**Evidence:**
- `hooks/pr_qa_gate.py:35`: `from pr_command_parse import ParseError, PrRequest, find_override, is_candidate, parse`
- `hooks/pr_qa_gate.py:36`: `from qa_verdict_store import (`

**Impact:**
Roughly 40–60 ms of avoidable import time per shell call on this Windows machine, on top of the interpreter start-up. It bites at session scale: hundreds of shell calls per session.

**Reproduction Steps:**
1. `printf '%s' '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | python -X importtime hooks/pr_qa_gate.py`

**Recommended Fix:**
Move `is_candidate` and its regex into a tiny import-light module, or inline them in `pr_qa_gate`. Import the parser, the store and `shutil` lazily inside `evaluate` once the prefilter has matched.

---

### [INFO] A valid PASS verdict is still denied when the body carries a short `QA-Override:`

**Category:** Maintainability
**File(s):** `hooks/pr_qa_gate.py:180-182`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_check` returns the "reason too short" deny before it looks up the verdict. A tree with a recorded PASS is therefore denied if the body also says something like `QA-Override: none`. This conforms to the plan, which puts the A7 step 3 override check first. It is surprising, though: the "too short" deny exists to stop a lazy override, and with a PASS record there is nothing to override.

**Evidence:**
- `hooks/pr_qa_gate.py:181-182`: `if short is not None and not reason:` / `return _short_reason(short)`.
- Live run with a PASS record: `... "permissionDecisionReason": "PR blocked by the QA gate: the QA-Override reason is too short (4 chars, need 15+)..."`.

**Impact:**
A false deny on a reviewed tree. The remedy (delete the line) is obvious from the message.

**Reproduction Steps:**
1. Record a PASS for HEAD.
2. Run the hook with `gh pr create --title t --body 'QA-Override: none'`.
3. Expected (arguably): allow. Actual: deny.

**Recommended Fix:**
Optional. Evaluate the verdict first when the override is short, and deny "too short" only when the verdict would also deny.

---

### [INFO] D11 says the override nudge mentions unverified blockers; A10 made that optional and it was not built

**Category:** Maintainability
**File(s):** `hooks/qa_override_nudge.py:126-131`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The two parts of the plan disagree:
- Decision D11 says: "the record stores `unverified_blockers: N`, and the A10 nudge mentions it".
- A10 step 3 marks the same thing "Optional".

The nudge surfaces only overrides. The recorder banner and the record field are present. The PASS_WITH_FINDINGS-with-unverified-blockers case is therefore surfaced only once, in the recorder output.

**Evidence:**
- `hooks/qa_override_nudge.py:126`: `lines = [f"{len(entries)} QA override(s) logged since last session in {repo}"]`. Nothing in the module reads `unverified_blockers`.

**Impact:**
A severe finding that could not be verified, and did not block, is easier to forget after the session ends.

**Reproduction Steps:**
1. Record a report with one Major `[UNVERIFIED]` finding.
2. Start a new session: no reminder.

**Recommended Fix:**
Build the optional line, or amend D11 so that the plan matches what shipped.

---

### [INFO] Cross-module use of private helpers, and an unplanned (but required) Codex regeneration

**Category:** Maintainability
**File(s):** `hooks/pr_qa_gate.py:37`, `scripts/record_qa_verdict.py:104`, `harnesses/codex/agents/builder*.toml`
**Confidence:** [VERIFIED]
**Status:** Confirmed

**Description:**
`pr_qa_gate` imports `_git` and `_rev`, and the recorder calls `store._visible_lines`. These are underscore-private names in `qa_verdict_store`. This was already logged. The parser's use of `shell_write_targets._WRAPPERS` and `_split_segments` is sanctioned by the plan.

Commit f06e624 regenerates three Codex builder agents, which the plan did not ask for. I checked the base snapshot (89f7f49, via `git archive`): `gen_codex_agents.py --check` exits 1 there. The regeneration is therefore needed to meet A4's acceptance criterion ("`gen_codex_agents.py --check` … green"). It is a justified scope addition, not a deviation.

**Evidence:**
- `hooks/pr_qa_gate.py:37`: `_git, _rev, append_override, default_base, is_exempt, read_record, resolve_ref,`
- `scripts/record_qa_verdict.py:104`: `m = _SUMMARY_RE.search("\n".join(store._visible_lines(text)))`

**Impact:**
Refactors of the store's private helpers can break two other modules without any signal from the names.

**Reproduction Steps:**
N/A (structural).

**Recommended Fix:**
Promote `git`, `rev` and `visible_lines` to public names in `qa_verdict_store`.

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| A2 | Interface (`is_exempt`, `VERDICTS`, `store_dir`, `resolve_ref`, `default_base`, records, header, findings, `derive_verdict`, `count`, `unverified_blockers`, `verify_integrity`, `append_override`) | Met | `hooks/qa_verdict_store.py:43-349`; `tests/test_qa_verdict_store.py` |
| A2 | Under 350 lines; total apart from `parse_findings`; ruff green | Met | 349 lines; ruff "All checks passed!" |
| A3 | Prefilter is one regex search and never raises; `parse` / `ParseError` per D5; `find_override` | Met (but see the first and fifth findings for detection gaps) | `hooks/pr_command_parse.py:83-115`; `tests/test_pr_command_parse.py` |
| A3 | `check_file_guard.py` and `shell_write_targets.py` unchanged; under 400 lines | Met | not in `git diff --stat`; 331 lines |
| A4 | Passes 7–8, header (Commit, Tree, Verdict, NONE), Open/Fixed, recorder, re-review, carve-out, under 300 lines, Codex regenerated | Met | `agents/reviewer.md:96-219` (253 lines); `harnesses/codex/agents/reviewer.toml:224`; `gen_codex_agents.py --check` rc 0 |
| A4 | Exit-1 handling | Met with a sensible refinement: a `dirty` result stops and reports rather than "fix and re-run" (commit 9ca8518) | `agents/reviewer.md:211-212` |
| A5 | Exit paths, dirty overlap, base resolution, Severity Summary warning, D11 banner, findings table, idempotent, under 250 lines | Met | `scripts/record_qa_verdict.py` (196 lines); `tests/test_record_qa_verdict.py` (41 tests); live recorder run in a scratch repo |
| A6 | Step 0 docs moved, CI-fix commit, reviewer prompt, mandatory Step 2, skip rule, DELIVER `--body-file`, net growth under 60 | Met | `agents/orchestrator.md` diff +58/−32; `tests/test_post_build_qa_charters.py` |
| A7 | `evaluate` flow (prefilter, D5, override first, repo, head, PR exemption, verdict, report-only carry-over, deny text); under 400 lines | Met (see the second, third and fourth findings for edge behaviour) | `hooks/pr_qa_gate.py` (251 lines) |
| A7 | No subprocess on the prefilter-negative path | Met | `tests/_pr_qa_gate_fixture.py:216-219` patches `subprocess.run` / `Popen` |
| A8 | Matcher per D10, `onFailure: block`, `timeout: 10`, no `if`, docstring facts, both call sites, idempotent, under 60 lines | Met | `install.py` +38; `tests/test_install_pr_qa_gate.py` |
| A10 | `override_nudge`, watermark, cap of 5, atomic advance, a corrupt watermark repeats once, never raises, wired in `harvest_nudge.main` | Met | `hooks/qa_override_nudge.py` (134 lines); `hooks/harvest_nudge.py` +5 code lines |
| A10 | Optional line listing records with unverified blockers (D11) | Partial (optional, not built) | the eighth finding (INFO) |
| TA1 | Store and recorder cases listed in the plan | Met | `tests/test_qa_verdict_store.py`, `tests/test_record_qa_verdict.py` |
| TA2 | Parser fixtures, `is_candidate` totality, negatives, `find_override` | Met | `tests/test_pr_command_parse.py` |
| TA3 | Rows 1–38 | Met | `test_row01` … `test_row38` all present across `tests/test_pr_qa_gate.py` and `tests/test_pr_qa_gate_bodies.py`; 77 tests OK |
| TA4 | Matcher, `onFailure`, `timeout`, no `async`, idempotence, coexistence with the check-file guard | Met | `tests/test_install_pr_qa_gate.py` |
| TA5 | Charter pins | Met | `tests/test_post_build_qa_charters.py` |
| TA6 | Nudge cases, including a corrupt watermark repeating once and `harvest_nudge.main` | Met | `tests/test_qa_override_nudge.py:76-293` |
| A9 | hooks.md section, limitations, nudge, tool-guards entry, README, AGENTS.md, Codex docs, `gen_lifecycle` net-zero, no bare issue refs | Met (the fail-open list is incomplete; see the second finding) | `docs_site/docs/hooks.md:158-218`; `gen_lifecycle.py` +10/−10; no bare `#N` in added lines |
| — | Unplanned: Codex builder regeneration | Justified (needed for A4's `--check`) | the ninth finding (INFO) |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Existing check-file guard wiring | Pass | Separate group; `test_wiring_the_gate_leaves_the_check_file_guard_untouched` |
| `harvest_nudge` SessionStart output | Pass | The override block is appended last and only prints when non-empty. It adds one `git rev-parse` per startup or resume |
| Memory note "hooks siblings are two module objects" (`~/.claude/memory/repo/nescio-ai/hooks-siblings-are-two-module-objects.md`) | Pass | Row 3 patches both `gate.parse` and the bare `pr_command_parse.parse`, plus `subprocess.run` / `Popen`. The nudge test patches the bare `qa_override_nudge` module |
| `shell_write_targets` / `check_file_guard` untouched | Pass | Not in the diff |
| Codex generator check | Pass | Green at HEAD; it was red at base |
| Verdict/record lifecycle (record → gate → report-only carry-over → integrity) | Pass | Live: the recorder printed `recorded PASS for tree 0c0bb0e…`, then the gate allowed. Without a record it denied |
| Fail-closed contract after positive identification (D5) | Warning | Holds for exceptions. Does not hold for structurally parsed misses (first finding) or git failures in `store_dir` (second finding) |

## Recommendations

1. Before merge, cheap fixes: accept `gh pr new`; skip shell keywords in `_command_word`; add the token-subsequence fail-closed fallback (first finding, which also covers most of the fifth).
2. Make `_chdir` ignore non-existent targets, and make `store_dir` distinguish "not a repo" from "git failed" (second finding).
3. Translate MSYS paths in `_read_body_file` (third finding). Anchor `QA-Override:` to the start of a line, or reject a leading placeholder (fourth finding).
4. Document whichever bypasses remain open in the hooks.md Limitations and fail-open list.
5. Optional follow-ups: lazy imports (sixth finding), verdict-before-short-override (seventh), the D11 nudge line (eighth), public store helpers (ninth).

## Files Reviewed

- `hooks/pr_command_parse.py`, `hooks/pr_qa_gate.py`, `hooks/qa_verdict_store.py`, `hooks/qa_override_nudge.py`, `hooks/harvest_nudge.py` (diff and `main`), `hooks/shell_write_targets.py` (`_WRAPPERS`, `_split_segments`)
- `scripts/record_qa_verdict.py`, `install.py` (diff and `_wire_command_hook` docstring)
- `agents/reviewer.md`, `agents/orchestrator.md` (diff), `harnesses/codex/agents/reviewer.toml`, `harnesses/codex/agents/builder.toml` (diff)
- `docs_site/docs/hooks.md`, `docs/design/tool-guards.md`, `README.md`, `AGENTS.md`, `docs_site/docs/outside-claude-code.md`, `harnesses/codex/README.md` (grep)
- `tests/_pr_qa_gate_fixture.py`, `tests/test_pr_qa_gate.py`, `tests/test_pr_qa_gate_bodies.py`, `tests/test_pr_command_parse.py`, `tests/test_qa_verdict_store.py`, `tests/test_record_qa_verdict.py`, `tests/test_qa_override_nudge.py`, `tests/test_install_pr_qa_gate.py`, `tests/test_post_build_qa_charters.py` (run, plus test inventories)
- `.sisyphus/plans/post-build-qa.md` (PR A), `.sisyphus/discovery/post-build-qa.md` (grep)
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`, `hooks-siblings-are-two-module-objects.md`
