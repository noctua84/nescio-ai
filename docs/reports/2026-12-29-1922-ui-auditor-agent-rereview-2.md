# QA Audit Report: UI auditor agent (`ui-auditor`), PR B, re-review 2

**Date:** 2026-12-29
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-29-1713-ui-auditor-agent-rereview.md` (PASS_WITH_FINDINGS at f5fbe7a). Commits since its report commit 0c135ee: 5fee44b ([fix]), 3ac74ee ([test]), 93bafe1 ([fix]). I re-checked both of its Minors and skimmed the whole branch against `origin/main` (58a0916). Plan: `.sisyphus/plans/ui-auditor.md`.
**Commit:** 93bafe1cef14bef5c6cfd3ef5f10107e8ff4389b
**Tree:** 0e0582d6a8e60a444194a0cc3783f77ba560bdac
**Verdict:** PASS_WITH_FINDINGS — both earlier Minors are fixed; moving the group check introduced one new Minor, and one Minor is an unpinned change
**Severity Summary:** 0 Critical | 0 Major | 2 Minor | 5 Info

## Executive Summary

Both Minors from re-review 1 are fixed. I ran the new Windows start line in a fresh `mktemp -d` on this host. It worked with a plain path, a path with a space and a path with parentheses. The old unquoted form still fails with a space, so the fix is real. On POSIX, `ps … | tr -d ' '` removes the padding. Running the group check after readiness is sound: if the server answers, `setsid()` has already run.

Moving the check into the readiness step brought one new Minor. The check still reads `$P`, but the readiness poll runs in a later Bash call, where `$P` is unset. In that call the comparison is `[ "" = "" ]`, which is true, so the check always passes. It fails open, but no wrong process gets killed, because the kill-time identity check uses the literal `<pid>`. The second Minor: the orchestrator's new "padding trimmed" clause (93bafe1) has no test. The new charter tests do bite, and I confirmed this with my own mutations.

## Findings

### [MINOR] The post-readiness group check reads `$P`, which is unset in a later Bash call, so the check always passes

**Category:** Regression
**File(s):** `agents/ui-auditor.md:108`, `agents/ui-auditor.md:115`, `agents/ui-auditor.md:132-135`, `tests/test_ui_auditor_charter.py:122-124`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
`$P` is set only in the start call. The charter says that call is a single Bash call. Before 5fee44b, the group check sat in that same call, so `$P` was always set. 5fee44b moved the check after the readiness poll, which can take up to two minutes. That poll is a separate bullet and in practice a separate Bash call, because two minutes is the Bash tool's default timeout. Shell variables do not carry over between Bash calls.

If the agent copies the snippet as written, `$P` is empty. `ps -o pgid= -p` then gets no PID argument, writes its error to stderr and prints nothing to stdout. The test becomes `[ "" = "" ]`, which is true. So the `kill -TERM $P` / `BLOCKED` branch can never run. The other lifecycle steps that run in later calls use the placeholder `<pid>` (verify at line 129, stop at lines 136-139). Only this snippet uses the shell variable.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:108`: `` - **Start, elsewhere.** Write `<command>` to `$SCRATCH/start.sh`. In one Bash call, ``
`agents/ui-auditor.md:115`: `` P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid" ``
`agents/ui-auditor.md:132`: `` - **Wait for readiness.** Poll the URL until it answers, up to two minutes. If it ``
`agents/ui-auditor.md:134`: `` answers, elsewhere, check `[ "$(ps -o pgid= -p $P | tr -d ' ')" = "$P" ]` (checked ``
`agents/ui-auditor.md:135`: `` sooner it can race `setsid`); if not, `kill -TERM $P` and return `BLOCKED`. ``
`agents/ui-auditor.md:129`: `` file and compare it with `server.pid`; elsewhere `ps -o pgid= -p <pid> | tr -d ' '` ``
`tests/test_ui_auditor_charter.py:123`: `` r"""check `\[ "\$\(ps -o pgid= -p \$P \| tr -d ' '\)" = "\$P" \]`[^;]*;""" ``

I checked the shell semantics on this host:
`P=; if [ "$(ps -o pgid= -p $P 2>/dev/null | tr -d ' ')" = "$P" ]; then echo "check PASSES with P unset"; …` printed `check PASSES with P unset`.

This is `[INFERRED]`, not `[VERIFIED]`, for two reasons. Whether an agent re-runs the snippet in a new call without setting `P` again depends on the agent. And procps/BSD `ps` print their missing-argument error to stderr; that is documented, but I did not run it here.

**Impact:**
The start-time guard is a silent no-op, and the test (line 123) pins the no-op form. Safety still holds: the kill-time check uses `<pid>` and refuses to kill on a mismatch. So a server that does not lead its own group is not caught at start. It is caught only at stop, where it is reported as a stale PID and left running.

**Reproduction Steps:**
1. In any bash, run `P=; [ "$(ps -o pgid= -p $P | tr -d ' ')" = "$P" ] && echo pass`.
2. Expected: the check fails, because there is no PID. Actual: it prints `pass`.

**Recommended Fix:**
Use the placeholder, as the verify bullet does: `` check `[ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ]` ``, and `` `kill -TERM <pid>` ``, with `<pid>` taken from `server.pid`. This is the same length, so the charter stays at 260 lines. Update `START_GROUP_CHECK` and `READY_CHECK` in the tests. You could also add a pin that no snippet outside the start bullet uses `$P`.

---

### [MINOR] The orchestrator's "padding trimmed" clause (93bafe1) is not pinned

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:759`, `tests/test_ui_auditor_charter.py:243-244`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
93bafe1 adds the trim to the orchestrator's recovery identity check. No test was added or changed in that commit. The recovery pin stops matching just before the new clause, so deleting the clause passes every test. The charter's two trims have pins and mutation tests. The orchestrator's recovery is the third place where a pgid is compared, and it has neither. This goes against the project rule "Test-cover the changes you make" (`CLAUDE.md`, Engineering defaults).

**Evidence:**
At 93bafe1, `agents/orchestrator.md:759`: `` (`ps -o lstart=,pgid=`), with the group ID's padding trimmed. Then kill that tree (`MSYS_NO_PATHCONV=1 ``
`tests/test_ui_auditor_charter.py:243-244`: `` posix = re.search(r"on posix, the same start time and a process group id equal to the pid" `` / `` r" \(`ps -o lstart=,pgid=`\)", lower) ``
Searching `tests/` for `padding trimmed` finds nothing. `git show --stat 93bafe1` touches only `agents/orchestrator.md`.

**Impact:**
A later edit can drop the clause without any test failing. The orchestrator would then compare the padded pgid, and that comparison is false for a correct group. That is the same bug as Minor 2 of re-review 1. It fails safe: the server is left running and reported as stale.

**Reproduction Steps:**
1. Delete `, with the group ID's padding trimmed` from `agents/orchestrator.md:759`.
2. Run `python -m unittest tests.test_ui_auditor_charter`.
3. Expected: a failure. Actual: all 72 tests pass.

**Recommended Fix:**
Extend the `posix` regex in `_assert_recovery_gated_on_identity` to `…\(`ps -o lstart=,pgid=`\), with the group id's padding trimmed`. Then add a mutation test, in the same style as `test_stripping_any_pgid_trim_fails_the_trim_pin`, that removes the clause.

---

### [INFO] The trim pin has an exemption that nothing uses, and it would let an untrimmed read through

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:150-152`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_assert_pgid_reads_trimmed` skips any `ps -o pgid=` read that appears in the same sentence as "compare every pgid whitespace-trimmed". At HEAD, no read is in that sentence: the two real reads are on lines 129 and 134, and both are checked. So the exemption exempts nothing, but it would hide a regression. I added `` so `ps -o pgid= -p $P` is compared `` to that sentence and ran the assertion. It passed.

**Evidence:**
At 93bafe1, `tests/test_ui_auditor_charter.py:151`: `` if "compare every pgid whitespace-trimmed" in sentence: ``
My probe printed: `untrimmed read placed in exempt sentence: DOES NOT BITE`. Both HEAD hits are reported as `checked`.

**Recommended Fix:**
Remove the `continue` branch. The sentence holds no read, so the pin keeps passing at HEAD.

---

### [INFO] The setsid-fork case fails safe but leaves the server running

**Category:** Bug
**File(s):** `agents/ui-auditor.md:113-115`, `agents/ui-auditor.md:134-135`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
util-linux `setsid` forks only when its caller already leads a process group. In the Bash tool's non-interactive shell, a background job joins the shell's group, so `$!` is not a group leader. `setsid` then calls `setsid()` and execs in place, and `P` becomes the group ID. If `setsid` did fork, `P` would exit at once and the server would lead a different group. The check after readiness would then fail, and `kill -TERM $P` would hit a dead PID. The result is `BLOCKED` with the server left running: nothing wrong is killed, but the server leaks. The caller asked about this case. The design is right for the environment the charter targets, so this is not a defect.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:113`: `` L=; command -v setsid >/dev/null && L=setsid || set -m ``
`agents/ui-auditor.md:114`: `` $L sh "$SCRATCH/start.sh" >"$SCRATCH/server.out" 2>&1 </dev/null & ``

**Recommended Fix:**
None needed now. If it ever matters, `setsid -w` would keep `P` alive, but its group would still differ. A real fix would need the child's PID, which is out of scope.

---

### [INFO] The POSIX lifecycle has still not been run on a real util-linux or macOS shell (carried over)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:108-139`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
The builder could run only the Windows path. The trim and the move after readiness are correct on paper, and `tr -d ' '` is portable. The earlier open questions still stand: `set -m` without a TTY, and zsh on macOS. Running the cycle once on Linux and once on macOS would settle them, and would also confirm the `ps` stderr behaviour that the first Minor depends on.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:111`: `` control) gives the same group. Compare every pgid whitespace-trimmed: `ps` pads it. ``

**Recommended Fix:**
Name the gap in the PR body, and run the cycle once on Linux and once on macOS when a host is available.

---

### [INFO] ARIA snapshots may capture typed test-account values (carried over)

**Category:** Security
**File(s):** `agents/ui-auditor.md:157`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
Not changed in this round. The earlier report found it non-blocking. The charter is at 260 lines, its cap, so a fix now has to replace an existing line rather than add one.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:157`: `` - Take an `ariaSnapshot` of each screen and save it in the run directory; flag ``

**Recommended Fix:**
As before: take snapshots before credentials are typed, or after the auth screen is left.

---

### [INFO] Record the plan amendments in the PR body (carried over)

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:106`, `agents/ui-auditor.md:132-135`
**Confidence:** [VERIFIED]
**Status:** Open

**Description:**
There is still no PR. Add this round's changes to the list for the PR body: the quoted `start.cmd` path, which the builder proved and I proved again here, and the move of the POSIX group check after readiness.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:106` contains `` -ArgumentList '/c','\"$W\start.cmd\"' ``.

**Recommended Fix:**
List them in the PR body together with the earlier amendments.

---

### [MINOR] Windows start broke when the scratch path contained a space (re-review 1)

**Category:** Regression
**File(s):** `agents/ui-auditor.md:106`, `tests/test_ui_auditor_charter.py:183-185`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The element is now `'\"$W\start.cmd\"'`. Here is how the quoting passes through each layer:
- In bash double quotes, `\"` becomes `"`, and `\s` stays as it is.
- MSYS re-escapes the embedded `"` for the Windows command line, and `powershell.exe` turns it back into `"`.
- PowerShell sees the single-quoted literal `'"C:\…\start.cmd"'`.
- Windows PowerShell's `Start-Process` joins the elements unquoted, which gives `cmd.exe /c "C:\…\start.cmd"`.
- `cmd /c` keeps the quotes when the quoted string is an existing executable. Otherwise it strips one outer pair, which is harmless when the path has no space.

The pin now asserts the quoted element, and a mutation test that removes the quotes bites.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:106`: `` powershell.exe -NoProfile -Command "(Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','\"$W\start.cmd\"' -WorkingDirectory '$T' -RedirectStandardOutput '$W\server.out' -RedirectStandardError '$W\server.err' -PassThru -WindowStyle Hidden).Id | Set-Content -Encoding ascii '$W\root.pid'" </dev/null >/dev/null 2>&1 ``
I ran this exact line in a fresh `mktemp -d`, which I have since removed, using a `start.cmd` that only writes a marker file:
- `nospace`: root.pid written, marker written, `server.err` empty.
- `a b`: root.pid written, marker written, `server.err` empty.
- `a (b)`: root.pid written, marker written, `server.err` empty.
- The old unquoted form in `old a b`: no marker, and `server.err` held `Der Befehl "C:\Users\…\Temp\tmp.…\old" ist entweder falsch geschrieben oder`.

---

### [MINOR] The POSIX group check compared padded `ps` output and could race `setsid` (re-review 1)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:111`, `agents/ui-auditor.md:129`, `agents/ui-auditor.md:134-135`, `agents/orchestrator.md:759`
**Confidence:** [INFERRED]
**Status:** Fixed

**Description:**
Both reads are now piped through `tr -d ' '`. `$(…)` strips the trailing newline, so `" 1234\n"` becomes `1234`. The start check now runs only after the URL answers. The server is started by `sh`, and `setsid` execs `sh` only after `setsid()` has returned. So a server that answers proves the group already exists, and the race is gone. With `set -m` there was never a race, because bash calls `setpgid` on both sides of the fork. Mutation tests bite for each case: dropping either trim, moving the check into the start bullet, and moving it before readiness. I also ran my own probes: an alternative trim (`tr -d '[:space:]'`) is rejected. This is `[INFERRED]` only because POSIX `ps` was not run. The one gap in the new placement, the unset `$P`, is the first finding above.

**Evidence:**
At 93bafe1, `agents/ui-auditor.md:134`: `` answers, elsewhere, check `[ "$(ps -o pgid= -p $P | tr -d ' ')" = "$P" ]` (checked ``
`agents/ui-auditor.md:129`: `` file and compare it with `server.pid`; elsewhere `ps -o pgid= -p <pid> | tr -d ' '` ``
`python -m unittest tests.test_ui_auditor_charter`: `Ran 72 tests … OK`.

---

## Plan Conformance

This round fixes findings and adds no plan tasks. Plan conformance was assessed in round 1 and re-review 1, and its open amendments are carried in the INFO finding "Record the plan amendments in the PR body". The settled decisions in `.sisyphus/plans/ui-auditor.md` (Decisions, line 96 onward) were not re-opened.

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Re-review 1, Minor 1 | Windows start survives a spaced scratch path | Met | `agents/ui-auditor.md:106`; live run above |
| Re-review 1, Minor 2 | pgid compared trimmed; start check not racing `setsid` | Partial | `agents/ui-auditor.md:129,134`; the new check reads an unset `$P` (first finding) |
| Charter cap | `agents/ui-auditor.md` ≤ 260 lines | Met | `wc -l` → 260 |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Windows start/record/verify/stop | Pass | Live start verified with three path shapes; the stop and identity lines are unchanged |
| POSIX start/record | Pass | Start snippet unchanged apart from the moved check |
| POSIX start-time group check | Warning | Fails open when `$P` is unset (first finding) |
| POSIX verify-before-kill | Pass | Trimmed and uses `<pid>`; the kill still requires an exact match |
| Orchestrator Step 2a recovery | Pass | Consistent with the charter (start time plus trimmed pgid = PID); the new clause is unpinned (second finding) |
| Cleanup on every exit path / never kill by name or port | Pass | Unchanged; pins pass |
| Charter tests | Pass | 72 OK; new mutation tests bite; one exemption is a loophole (INFO) |
| Pre-PR gate exemption for this report | Pass | `hooks/qa_verdict_store.py:51-52` exempts `docs/*.md`; `hooks/pr_qa_gate.py:149-158` accepts an earlier recorded tree whose delta to head is exempt |
| Brain memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | No recorded failure mode for charter shell lifecycles; none reintroduced |

## Recommendations

1. Replace `$P` with `<pid>` in the post-readiness check and its `kill -TERM`, and update `START_GROUP_CHECK` / `READY_CHECK`. This is one line, with no growth.
2. Pin the orchestrator's "padding trimmed" clause, and add a mutation test for it.
3. Remove the unused exemption in `_assert_pgid_reads_trimmed`.
4. In the PR body, list the amendments and the POSIX path that has not been run.

## Files Reviewed

- `agents/ui-auditor.md` (whole file, at 93bafe1)
- `agents/orchestrator.md` (Step 2a, lines 735-762)
- `tests/test_ui_auditor_charter.py` (diff 0c135ee..93bafe1, plus lines 225-254)
- `docs/reports/2026-12-29-1713-ui-auditor-agent-rereview.md`
- `.sisyphus/plans/ui-auditor.md` (Decisions)
- `scripts/record_qa_verdict.py`, `hooks/pr_qa_gate.py`, `hooks/qa_verdict_store.py` (exemption logic)
- `agents/reviewer.md` (report format and verdict recording)
- Branch diff stat `origin/main...HEAD` (28 files)
