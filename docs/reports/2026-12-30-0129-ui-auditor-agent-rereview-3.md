# QA Audit Report: UI auditor agent (`ui-auditor`), PR B, re-review 3

**Date:** 2026-12-30
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-29-1922-ui-auditor-agent-rereview-2.md` (PASS_WITH_FINDINGS at 93bafe1, report commit 50f6ace). Commits since then: 91d6a18 ([fix], `agents/ui-auditor.md` only) and 619b8d6 ([test], `tests/test_ui_auditor_charter.py` only), read with `git diff 50f6ace..619b8d6`. Base: `origin/main` (58a0916).
**Commit:** 619b8d6b8f5a30be25e39aca033307bade2515ed
**Tree:** 28782dda9a0d6bb7fec51a084706044f235cae73
**Verdict:** PASS — re-review 2's two Minors and its exemption Info are fixed; only Info findings remain
**Severity Summary:** 0 Critical | 0 Major | 0 Minor | 6 Info

## Executive Summary

All three items from re-review 2 are fixed. The post-readiness group check now names `<pid>`, so it is no longer an empty-string compare. The orchestrator's "padding trimmed" clause is pinned. The dead `continue` exemption in the trim pin is gone. I ran my own in-memory mutations: a full revert of 91d6a18, `$P` in the Stop bullet, `$P` in the Windows identity block, and dropping, inverting or moving the orchestrator clause. Each one makes the new pins fail. The targeted suites pass (196 tests, 76 in the charter file) and ruff is clean.

Now that the check can fail, its `kill -TERM <pid>` branch can actually run. That branch conflicts with the charter's own "Kill only on an exact match" rule (Info 1). The outcome is still safe. `<pid>` is never defined in so many words, though the record format makes it clear (Info 2). The new `$P` pin misses the `${P}` form (Info 3). Three Infos carry over from re-review 2.

## Findings

### [INFO] The now-live readiness kill conflicts with "Kill only on an exact match"

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:128-131`, `agents/ui-auditor.md:134-135`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
Before 91d6a18 the group check compared `""` with `""`, so its kill branch could never run. Now it runs whenever the started PID does not lead its own group. That happens in the setsid-fork case (re-review 2, Info 2) and when `set -m` gives no job control. In those cases the charter gives two rules that disagree. The readiness bullet says to send `kill -TERM <pid>`. The "Verify before any kill" bullet counts the group ID as part of the identity, and says not to kill on a mismatch. Either way the safety property holds: `<pid>` is the process the auditor just started, and neither path kills another process or a whole group. In both cases the server can keep running after `BLOCKED`. If the kill is skipped, nothing stops it. If the kill is sent, it stops only `sh`, and the server child survives.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:129-130`: `` file and compare it with `server.pid`; elsewhere `ps -o pgid= -p <pid> | tr -d ' '` `` / `` must also still equal the PID. Kill only on an exact match. On a mismatch or a missing process, the PID ``
`agents/ui-auditor.md:131`: `` is stale: do not kill, report it, and check only that the port is free. ``
`agents/ui-auditor.md:134-135`: `` answers, elsewhere, check `[ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ]` (checked `` / `` sooner it can race `setsid`); if not, `kill -TERM <pid>` and return `BLOCKED`. ``
`agents/ui-auditor.md:126-127`: `` another), so the identity is `<pid>|<start time>` (`ps -o lstart=`, as in the `` / `` Start call) plus a group ID equal to the PID. ``

**Impact:**
An agent that follows the text literally gets contradictory instructions on a rare failure path. Both readings end in `BLOCKED` without killing the wrong process. Only the cleanup differs.

**Reproduction Steps:**
1. On a POSIX host where `$!` does not lead its group (no `setsid`, and `set -m` has no effect), follow the start and readiness steps.
2. The readiness check fails, and the bullet says `kill -TERM <pid>`.
3. "Verify before any kill" sees a pgid mismatch and says do not kill. The two rules disagree.

**Recommended Fix:**
The charter is at its 260-line cap, so reword in place. Either change the readiness clause to say the kill needs only a matching start time (for example "if not, `kill -TERM <pid>` (start time re-checked) and return `BLOCKED`"), or drop the kill and report the PID. Choose deliberately. The second option leaves the server running every time this path is hit.

---

### [INFO] `<pid>` is not defined as "the first field of `server.pid`"

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:115`, `agents/ui-auditor.md:134`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The caller asked whether `<pid>` is well defined at the readiness check. It is clear enough, but nothing states it. The charter defines its other placeholders inline: "`<run>` is your store run directory" and "`$S` is the Windows-form file path". `<pid>` appears only as the first field of the record format, `<pid>|<start time>`. The POSIX start block writes `$P` to `server.pid` and prints nothing, so the readiness call can only get the PID by reading that file. A capable agent will do so. It is also the same value the Verify and Stop bullets already use under the same name, so this is not a defect.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:115`: `` P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid" ``
`agents/ui-auditor.md:110`: `` (`<run>` is your store run directory). macOS has no `setsid`; `set -m` (job ``
`agents/ui-auditor.md:126`: `` another), so the identity is `<pid>|<start time>` (`ps -o lstart=`, as in the ``

**Recommended Fix:**
Optional. When a line is next reworded, add a short gloss such as "(`<pid>` is the first field of `server.pid`)" to an existing line in the Record or Verify bullet.

---

### [INFO] The `$P` pin does not catch the `${P}` form

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:144-153`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_assert_shell_var_only_in_start_block` matches `\$P\b`, which does not match `${P}`. I probed this in memory. Replacing `= "<pid>"` with `= "${P}"` in the readiness check passes this pin. `START_GROUP_CHECK` still catches it in that bullet, because that pin requires the literal `<pid>`. A `${P}` in the Stop or Verify bullets would get past both.

**Evidence:**
At 619b8d6, `tests/test_ui_auditor_charter.py:151`: `` for m in re.finditer(r"\$P\b", text): ``
Probe output: `DOES NOT BITE: ${P} brace form in readiness compare` and `bites: ${P} brace form (readiness pin)`.

**Recommended Fix:**
Use `r"\$\{?P\b"` and add a `${P}` subtest to `test_reading_p_in_the_readiness_check_fails_the_start_block_pin`.

---

### [INFO] The POSIX lifecycle has still not been run on a real util-linux or macOS shell (carried over)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:108-139`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
Not changed in this round. This matters more now that the readiness check is live: if `set -m` gives no job control without a TTY, or zsh refuses it on macOS, every POSIX run on that host fails `BLOCKED` at readiness. Running the cycle once on Linux and once on macOS would settle it.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:113`: `` L=; command -v setsid >/dev/null && L=setsid || set -m ``

**Recommended Fix:**
Name the gap in the PR body, and run the cycle on each platform when a host is available.

---

### [INFO] ARIA snapshots may capture typed test-account values (carried over)

**Category:** Security
**File(s):** `agents/ui-auditor.md:157`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
Not changed in this round, and still non-blocking.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:157`: `` - Take an `ariaSnapshot` of each screen and save it in the run directory; flag ``

**Recommended Fix:**
Take snapshots before credentials are typed, or after the auth screen is left.

---

### [INFO] Record the plan amendments in the PR body (carried over)

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:134-135`
**Confidence:** [VERIFIED]
**Status:** Open

**Description:**
There is still no PR. Add the move from `$P` to `<pid>` in the readiness check (91d6a18) to the amendments list, with the quoted `start.cmd` path and the move of the group check after readiness.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:134`: `` answers, elsewhere, check `[ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ]` (checked ``

**Recommended Fix:**
List it in the PR body.

---

### [MINOR] The post-readiness group check reads `$P`, which is unset in a later Bash call (re-review 2)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:134-135`, `tests/test_ui_auditor_charter.py:123-125`, `tests/test_ui_auditor_charter.py:144-153`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
91d6a18 replaces all three `$P` uses in the readiness check with `<pid>`. The only `$P` left in the charter is in the start block, which sets it in the same call. 619b8d6 re-pins `START_GROUP_CHECK` and `READY_CHECK` to `<pid>`. It also adds `_assert_shell_var_only_in_start_block`, with a mutation twin that puts `$P` back into the ps read, the compare and the kill, one at a time. In my probe, a full revert of 91d6a18 fails both that pin and the readiness pin, and so do `$P` in the Stop bullet and `$P` in the Windows identity block. `git grep '\$P\b' agents/` finds a single hit, line 115.

**Evidence:**
At 619b8d6, `agents/ui-auditor.md:134-135`: `` answers, elsewhere, check `[ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ]` (checked `` / `` sooner it can race `setsid`); if not, `kill -TERM <pid>` and return `BLOCKED`. ``
At 619b8d6, `tests/test_ui_auditor_charter.py:124`: `` r"""check `\[ "\$\(ps -o pgid= -p <pid> \| tr -d ' '\)" = "<pid>" \]`[^;]*;""" ``

---

### [MINOR] The orchestrator's "padding trimmed" clause is not pinned (re-review 2)

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:759`, `tests/test_ui_auditor_charter.py:258-260`, `tests/test_ui_auditor_charter.py:682-684`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
`_assert_recovery_gated_on_identity` now requires the clause right after `` (`ps -o lstart=,pgid=`) ``, and a mutation twin drops it. In my probe, dropping the clause, inverting it ("padding kept") and moving it out of place each fail the gate. The unchanged text passes.

**Evidence:**
At 619b8d6, `agents/orchestrator.md:759`: `` (`ps -o lstart=,pgid=`), with the group ID's padding trimmed. Then kill that tree (`MSYS_NO_PATHCONV=1 ``
At 619b8d6, `tests/test_ui_auditor_charter.py:259`: `` case.assertRegex(lower, r"\(`ps -o lstart=,pgid=`\), with the group id's padding trimmed\.", ``

---

### [INFO] The trim pin had an exemption that nothing used (re-review 2)

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:156-165`, `tests/test_ui_auditor_charter.py:769-773`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The `continue` exemption is gone, so every `ps -o pgid=` read must go through `| tr -d ' '`. The new twin puts an untrimmed read inside the "whitespace-trimmed" sentence, which is the case the old exemption let through, and the pin now fails on it. The sentence itself contains no `ps -o pgid=` read, so removing the exemption changes nothing at HEAD.

**Evidence:**
At 619b8d6, `tests/test_ui_auditor_charter.py:164-165`: `` case.assertTrue(flat[m.end():].startswith("| tr -d ' '"), `` / `` f"untrimmed pgid read: {flat[m.start():m.end() + 15]!r}") ``

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Re-review 2, Minor 1 | Readiness check works in a later Bash call | Met | `agents/ui-auditor.md:134-135` uses `<pid>`; pin at `tests/test_ui_auditor_charter.py:144-153` |
| Re-review 2, Minor 2 | Orchestrator trim clause pinned | Met | `tests/test_ui_auditor_charter.py:258-260`, twin at `:682-684` |
| Re-review 2, Info 1 | Trim-pin exemption removed | Met | `tests/test_ui_auditor_charter.py:156-165`, twin at `:769-773` |
| Charter cap | `agents/ui-auditor.md` stays at or under 260 lines | Met | `wc -l` gives 260; cap test passes |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| POSIX start block (`$P` set and recorded in one call) | Pass | Line 115 unchanged; `_assert_posix_start` passes |
| Post-readiness group check | Pass | Now live; see Info 1 for the kill-branch wording |
| Verify before any kill / Stop bullets | Pass | Unchanged; kill-gate pins pass |
| Orchestrator recovery gate | Pass | Text unchanged; new trim pin passes |
| Never kill by name or by port owner | Pass | Unchanged; pin passes |
| Targeted suites | Pass | `tests.test_ui_auditor_charter tests.test_agent_definitions tests.test_roster_name_collisions`: 196 OK (charter file: 76) |
| Lint | Pass | `uvx ruff@0.16.10 check .`: All checks passed |
| Repo memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | Read the index. The relevant note, `hooks-siblings-are-two-module-objects.md`, is about vacuous tests. The new twins sanity-check the unchanged text before they assert a failure (`_assert_bites`), so they are not vacuous. |

## Recommendations

1. (Info 1) Make the readiness kill branch agree with "Kill only on an exact match" by rewording in place, choosing deliberately between a start-time-only kill and no kill.
2. (Info 3) Widen the `$P` pin to `\$\{?P\b` and add a `${P}` subtest.
3. (Info 2) Optionally say that `<pid>` is the first field of `server.pid` when a nearby line is next reworded.
4. In the PR body, name the untested POSIX hosts and list the plan amendments, including 91d6a18.

## Files Reviewed

- `agents/ui-auditor.md` (Process Lifecycle, lines 95-142)
- `agents/orchestrator.md` (Step 2a recovery paragraph, lines 750-762)
- `tests/test_ui_auditor_charter.py` (helpers at lines 115-270, bite tests at lines 610-796)
- `tests/test_post_build_qa_charters.py` (`_pos`)
- `agents/reviewer.md`
- `docs/reports/2026-12-29-1922-ui-auditor-agent-rereview-2.md`
- `~/.claude/memory/repo/nescio-ai/MEMORY.md`
