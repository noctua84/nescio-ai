# QA Audit Report: UI auditor agent (`ui-auditor`), PR 309, re-review 4

**Date:** 2026-12-30
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-30-0129-ui-auditor-agent-rereview-3.md` (PASS at 619b8d6, report commit b1fea39), after changes made in response to the PR's automated review. Commits since then: 22fb59c ([fix], `agents/ui-auditor.md` only) and 1a49866 ([test], `tests/test_ui_auditor_charter.py` and the new `tests/test_ui_auditor_charter_bites.py` only), read with `git diff b1fea39..1a49866`. Context: `agents/orchestrator.md` Step 2a recovery paragraph at HEAD, and the brief `.sisyphus/discovery/post-build-qa.md`. Base: `origin/main` (58a0916).
**Commit:** 1a49866362a0e310affe7e8fdfbac90f2512a511
**Tree:** 380d876ff0b4f41d225aca911c03ba4fb8ec9f13
**Verdict:** PASS — the round-3 contradiction and the `${P}` gap are fixed, the test split is lossless, and only Info findings remain
**Severity Summary:** 0 Critical | 0 Major | 0 Minor | 8 Info

## Executive Summary

The contradiction is resolved. "Verify before any kill" names the readiness check as its one exception, and the readiness branch says exactly what is relaxed: a single `kill -TERM <pid>`, gated on the start time only, with no group signal and no `-KILL`. The single-PID TERM is safe. The start-time re-check rules out PID reuse in any realistic window, and leaving out the group signal is what stops the auditor from signalling its own shell's process group. Children that survive are reported, both by the readiness bullet and by the port check that follows. The test split is a pure move: an AST comparison finds all 76 earlier tests, with identical bodies apart from the intended `${P}` subtest, plus 4 new tests. Nothing runs twice. All 80 pass, and in my own probes the new pins bite.

What remains is wording and pin coverage, none of it blocking. The condition on the readiness kill comes in the sentence after the command (Info 1). The new pin does not hold the "say so" reporting duty (Info 2). The orchestrator calls a live non-leader "stale" (Info 3). The PR body is now out of date (Info 4).

## Findings

### [INFO] The readiness kill is stated first and limited in the next sentence, on two over-long lines

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:130`, `agents/ui-auditor.md:132-135`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The readiness bullet first gives an unconditional command, "if not, `kill -TERM <pid>` and return `BLOCKED`." The next sentence then limits it to "that single TERM (no group, no `-KILL`) only if `ps -o lstart= -p <pid>` still matches `server.pid`, else kill nothing". Read as a whole, this is unambiguous and agrees with the Verify bullet. An agent that acts on the first sentence alone would skip only the start-time re-check, and PID reuse within seconds of readiness is negligible. So a misreading costs almost nothing.

The other points are cosmetic:
- "matches `server.pid`" means its second field, the start time. That is implied but never stated.
- "the readiness check below" names the post-readiness pgid check by description. The same bullet also has a "stop the server" on the timeout path, and that stop is *not* part of the exception (see Info 5).
- Lines 130, 133 and 134 are 154, 154 and 168 characters. The rest of the prose in this section wraps at about 110. No markdownlint config exists, so no rule is broken. The long lines come from keeping the charter at its 260-line cap.

Note that `START_GROUP_CHECK` (`tests/test_ui_auditor_charter.py:123-125`) pins the exact text `if not, `kill -TERM <pid>` and return `BLOCKED``. Putting the condition first therefore means updating that pin and `READY_CHECK` too.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:130`: `` must also still equal the PID. Kill only on an exact match (the readiness check below is the one exception). On a mismatch or a missing process, the PID ``
`agents/ui-auditor.md:134`: `` sooner it can race `setsid`); if not, `kill -TERM <pid>` and return `BLOCKED`. A non-leader makes a group kill unsafe, so send that single TERM (no group, no `-KILL`) ``
`agents/ui-auditor.md:135`: `` only if `ps -o lstart= -p <pid>` still matches `server.pid`, else kill nothing; children may survive, so say so. ``
`tests/test_ui_auditor_charter.py:125`: `` r"""\s+if not, `kill -TERM <pid>` and return `BLOCKED`""") ``

**Impact:**
Readability only. Every reading ends in `BLOCKED` without a group signal and without signalling a reused PID.

**Reproduction Steps:**
1. Read `agents/ui-auditor.md:133-134` up to the first full stop.
2. The text tells you to send `kill -TERM <pid>` with no condition. The condition only appears on line 134-135.

**Recommended Fix:**
Optional. When the bullet is next reworded, put the condition first, for example: "if not, and `ps -o lstart= -p <pid>` still matches the start time in `server.pid`, send one `kill -TERM <pid>` (no group, no `-KILL`), else kill nothing; return `BLOCKED` and say children may survive." Re-pin `START_GROUP_CHECK` and `READY_CHECK` in the same change.

---

### [INFO] The new pin does not hold the "children may survive, so say so" reporting duty

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:280-295`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`_assert_readiness_stop_gated` pins the exception pointer, the start-time gate, "else kill nothing", the single TERM, and the absence of `-KILL` and group kills. It does not pin the clause that tells the auditor to report that children may survive. This is the only thing that makes a leaked server visible on this path. In my in-memory probe, removing `; children may survive, so say so` passes the pin. The general rules, "If the port is still held afterwards, report it" (pinned by `_assert_never_kills_by_name_or_port`) and "If a cleanup step fails, the Cleanup section says so plainly", still cover a child that holds the port. A child that does not hold the port is covered only by this clause. The `else kill nothing` regex also anchors on a prefix: "else kill nothing unless …, then kill it" passes the pin. That mutation is contrived, and I mention it only for completeness.

**Evidence:**
At 1a49866, `tests/test_ui_auditor_charter.py:290-291`: `` case.assertRegex(branch, r"only if `ps -o lstart= -p <pid>` still matches `server\.pid`," `` / `` r" else kill nothing") ``
Probe output: `DOES NOT BITE: drop 'children may survive, so say so'` and `DOES NOT BITE: weaken: else kill nothing -> else kill it anyway`.

**Recommended Fix:**
Add `case.assertRegex(branch, r"else kill nothing; children may survive, so say so\.")`, which pins both points at once, and add a mutation twin that drops the clause.

---

### [INFO] Orchestrator recovery calls a live non-leader a "stale PID" and kills nothing (acceptable)

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:757-761`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
The caller asked whether it is acceptable that recovery kills nothing for a dead run whose server did not lead its own group. It is. The orchestrator gates on start time *and* pgid equal to the PID, so a non-leader fails the gate, nothing is killed, and the PID is reported as stale. That is the conservative choice, and it matches the auditor's own Stop path, which also refuses on a pgid mismatch. The case is also narrow. A run whose server is a non-leader returns `BLOCKED` at the readiness check, which writes a Cleanup section. Recovery runs only when the report has *no* Cleanup section. So recovery can meet a non-leader only if the auditor died between the start and the end of the readiness check, a window of at most about two minutes. Copying the auditor's start-time-gated TERM into the orchestrator would add a second exception to the kill gate to save at most one `sh` process. The server child would survive either way.

Two small inaccuracies remain. A live non-leader is called "stale", which suggests the process is gone when it is in fact still running. And "Confirm the port is free" does not say what to do if the port is held, although the charter does.

**Evidence:**
At 1a49866, `agents/orchestrator.md:758-759`: `` Win32_Process`); on POSIX, the same start time and a process group ID equal to the PID `` / `` (`ps -o lstart=,pgid=`), with the group ID's padding trimmed. Then kill that tree (`MSYS_NO_PATHCONV=1 ``
`agents/orchestrator.md:761`: `` if it survives). On a mismatch kill nothing and report the stale PID. Confirm the port is free. The ``
`agents/ui-auditor.md:144`: `` - Stop the server and remove `$SCRATCH` on every exit path, `BLOCKED` included. ``

**Recommended Fix:**
Optional, and no kill logic needs to change. When the paragraph is next edited, change it to "report the PID as stale or not a group leader, and report a held port", so that the user knows a server may still be running.

---

### [INFO] The PR body is out of date after 22fb59c and 1a49866

**Category:** Maintainability
**File(s):** PR 309 body
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The PR body was read with `gh pr view 309` (the PR head is still b1fea39, since this round has not been pushed). These parts are now wrong or missing:
- It says `tests/test_ui_auditor_charter.py` has 76 tests. It now has 52, and `tests/test_ui_auditor_charter_bites.py` has 28.
- Two Known limits are now fixed: "Possible conflict in the readiness group check" and "The `$P`-placement pin matches `$P` but not `${P}`".
- "Changes beyond the original plan" does not list the single-PID, start-time-gated TERM. That is a deviation from the brief's "kill process tree" (`.sisyphus/discovery/post-build-qa.md:149`), and it was made on purpose.

**Evidence:**
At 1a49866, `.sisyphus/discovery/post-build-qa.md:149`: `` Free dedicated port; confirm served build is this worktree; kill process tree (`taskkill /T`). ``
PR body (current): `` `tests/test_ui_auditor_charter.py` has 76 tests. `` and `` **Possible conflict in the readiness group check (Info):** ``

**Recommended Fix:**
Before pushing:
- Update the test counts and name the new file.
- Move the two fixed limits out of Known limits.
- Add an amendment: "a non-leader at readiness gets one start-time-gated `kill -TERM <pid>`, never a group kill or `-KILL`; children may survive and are reported".

---

### [INFO] A non-leader that never answers gets nothing killed, unlike one that answers

**Category:** Bug
**File(s):** `agents/ui-auditor.md:132-133`, `agents/ui-auditor.md:128-131`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
On the timeout path ("If it never does, stop the server"), the general Stop bullets apply. Their identity check includes the pgid, so a non-leader fails it and nothing is killed. The PID is also called "stale", though it is live. On the answered path, the same non-leader gets the start-time-gated TERM. Both outcomes are safe, and the leaked server is visible through the port check either way. Only the clean-up differs between the two paths. A reader could also take "the readiness check below" to cover the timeout stop, which sits in the same bullet. That reading would still be safe, because the readiness branch's own gate applies.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:132-133`: `` - **Wait for readiness.** Poll the URL until it answers, up to two minutes. If it never does, stop the `` / `` server and return `BLOCKED` with the redacted log tail. Once it answers, elsewhere, check ... ``
`agents/ui-auditor.md:131`: `` is stale: do not kill, report it, and check only that the port is free. ``

**Recommended Fix:**
None needed for safety. If the bullet is reworded under Info 1, consider applying the same single TERM on the timeout path, or say in so many words that the exception covers only the post-readiness check.

---

### [INFO] `<pid>` is still not defined as "the first field of `server.pid`" (carried over)

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:115`, `agents/ui-auditor.md:133-135`
**Confidence:** [VERIFIED]
**Status:** Open

**Description:**
This was not changed in this round. The readiness branch now uses `<pid>` four times and `server.pid` once, so the meaning is clearer from context than before.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:115`: `` P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid" ``

**Recommended Fix:**
Optional, as in re-review 3.

---

### [INFO] The POSIX lifecycle has still not been run on a real util-linux or macOS shell (carried over)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:108-144`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
This was not changed in this round, and the PR body already names it. A live POSIX run would also settle whether the non-leader branch (Info 5 and the readiness exception) ever fires on a real host.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:113`: `` L=; command -v setsid >/dev/null && L=setsid || set -m ``

**Recommended Fix:**
Run the cycle once on Linux and once on macOS when a host is available.

---

### [INFO] ARIA snapshots may capture typed test-account values (carried over)

**Category:** Security
**File(s):** `agents/ui-auditor.md:157`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
This was not changed in this round, and it does not block the PR.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:157`: `` - Take an `ariaSnapshot` of each screen and save it in the run directory; flag ``

**Recommended Fix:**
Take snapshots before credentials are typed, or after the auth screen is left.

---

### [INFO] The now-live readiness kill conflicts with "Kill only on an exact match" (re-review 3, Info 1; PR review Minor on `:135`)

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:130`, `agents/ui-auditor.md:134-135`, `tests/test_ui_auditor_charter.py:280-295`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The Verify bullet now names the readiness check as its one exception. The readiness branch states what is relaxed: the pgid match. It also states what is still required: an `lstart` match against `server.pid`. Both bullets now say the same thing.

The single-PID TERM is safe:
- `<pid>` is `$!` from the auditor's own start.
- A reused PID would need a start time equal to the recorded one, to the second. A process cannot have that, because it can only start after the original has died.
- The only remaining gap is the time between the `ps` read and the `kill`. The normal Stop path has the same gap.
- Leaving out the group signal matters. With `set -m` and no job control, the server shares the auditor shell's process group, so `kill -- -<pgid>` could hit the agent's own session.

Children that survive are reported, both by "children may survive, so say so" and by "If the port is still held afterwards, report it". `_assert_readiness_stop_gated` pins the new wording, and three twins (5 mutations) check that it bites. In my own probes, these mutations all fail the pin:
- reverting 22fb59c;
- "an exception" in place of "the one exception";
- a group kill in the else branch;
- dropping the rationale clause;
- dropping the unconditional `kill -TERM <pid>`.

**Evidence:**
At 1a49866, `agents/ui-auditor.md:130`: `` must also still equal the PID. Kill only on an exact match (the readiness check below is the one exception). On a mismatch or a missing process, the PID ``
`agents/ui-auditor.md:135`: `` only if `ps -o lstart= -p <pid>` still matches `server.pid`, else kill nothing; children may survive, so say so. ``
`tests/test_ui_auditor_charter.py:285-286`: `` case.assertRegex(verify, r"Kill only on an exact match" `` / `` r" \(the readiness check below is the one exception\)\.") ``
Probe output: `bites: revert 22fb59c (readiness pin)`, `bites: invert else-branch: else kill the group`, `bites: drop 'one exception' -> 'an exception'`.

---

### [INFO] The `$P` pin does not catch the `${P}` form (re-review 3, Info 3; PR review Info)

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:151`, `tests/test_ui_auditor_charter_bites.py:223-233`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The pattern is now `\$\{?P\b`, and the readiness twin gained a `brace form` subtest. In my own probes, a `${P}` in the Stop bullet and a `${P}` in the Verify bullet each fail the pin. Those were the two places that got past both pins in round 3.

**Evidence:**
At 1a49866, `tests/test_ui_auditor_charter.py:151`: `` for m in re.finditer(r"\$\{?P\b", text): ``
Probe output: `` bites: ${P} in Stop bullet -- ... 'entity check, `kill -TERM -- -${P}`, then `` and `` bites: ${P} in Verify bullet ``.

---

### [INFO] Test split into `test_ui_auditor_charter_bites.py` (lossless)

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py`, `tests/test_ui_auditor_charter_bites.py`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
This is not a defect. It is recorded so the pure-move claim is backed by checked content, as the memory note `pure-move-claims-need-content-proof.md` asks. I parsed both refs with `ast` and compared every `test*` method body:
- All 76 tests at b1fea39 are present at 1a49866, and none was dropped.
- The only body that changed is `test_reading_p_in_the_readiness_check_fails_the_start_block_pin`, which gained the intended `${P}` subtest.
- There are 4 new tests: 1 pin and 3 twins.
- The moved `setUpClass`, `READY_CHECK` and `_assert_bites` match their originals.
- The bites module imports only helpers and `STEP2A_HEADING`, and no `TestCase` class. `discover` and the dotted-module run both report 80 tests: 52 in the charter file across 4 classes, and 28 in the bites file across 2 classes. No test name appears twice.
- Both files are under the 800-line test tripwire (643 and 242 lines).
- Each commit stays inside its phase: 22fb59c touches only `agents/ui-auditor.md`, and 1a49866 touches only `tests/`.

**Evidence:**
Probe output: `old 76 new 80`, `dropped: []`, `BODY CHANGED: test_reading_p_in_the_readiness_check_fails_the_start_block_pin`.
At 1a49866, `tests/test_ui_auditor_charter_bites.py:35-40`: `` class _Bites: `` … `` check(self, original)  # sanity: the real text passes ``

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Re-review 3, Info 1 / PR review Minor `:135` | Readiness kill agrees with the kill gate | Met | `agents/ui-auditor.md:130`, `:134-135`; pin `tests/test_ui_auditor_charter.py:280-295` |
| Re-review 3, Info 3 / PR review Info | `${P}` caught | Met | `tests/test_ui_auditor_charter.py:151`; twin `tests/test_ui_auditor_charter_bites.py:229` |
| Test tripwire | Test files under 800 lines, lossless split | Met | 643 + 242 lines; AST compare as above |
| Charter cap | `agents/ui-auditor.md` at or under 260 lines | Met | `wc -l` gives 260; cap test passes |
| Brief "kill process tree" | Tree kill on Stop | Met, with a deliberate deviation | Stop bullets unchanged; the readiness non-leader path kills one PID only (Info 4: list it as an amendment) |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Verify before any kill / Stop bullets | Pass | Only the exception pointer was added; `_assert_kill_gated_on_identity` passes |
| Post-readiness group check | Pass | `START_GROUP_CHECK` and `READY_CHECK` still match at HEAD |
| Never kill by name or port owner | Pass | Unchanged; pin passes |
| Cleanup on every exit path | Pass | Unchanged; pin passes |
| Orchestrator recovery gate | Pass | Text unchanged; see Info 3 |
| Targeted suites | Pass | `discover -p "test_ui_auditor*"`: 80 OK; `tests.test_agent_definitions tests.test_roster_name_collisions`: 120 OK |
| Lint | Pass | `uvx ruff@0.16.10 check .`: All checks passed |
| Repo memory (`~/.claude/memory/repo/nescio-ai/`) | Pass | `pure-move-claims-need-content-proof.md`: the split was checked by content, not line count. `hooks-siblings-are-two-module-objects.md`: the bites module imports helpers only, so there is no two-module-object class duplication, and every twin sanity-checks the real text first. `module-gate-ack-belongs-in-the-pr-body-upfront.md`: no file over the tripwire grew in this round |

## Recommendations

1. (Info 4) Update the PR body before pushing: new test counts, the two fixed Known limits, and the single-PID TERM amendment.
2. (Info 2) Pin `else kill nothing; children may survive, so say so.` and add a drop twin.
3. (Info 1, Info 5) When the readiness bullet is next reworded, put the condition first, say whether the timeout stop is covered, and re-pin `START_GROUP_CHECK` and `READY_CHECK` with it.
4. (Info 3) Optionally reword the orchestrator's mismatch report to "stale or not a group leader", and say to report a held port.
5. Carried over: run the POSIX cycle on Linux and macOS, take ARIA snapshots outside the credential screen, and optionally define `<pid>`.

## Files Reviewed

- `agents/ui-auditor.md` (Process Lifecycle, lines 100-144; Cleanup template, lines 218-224)
- `agents/orchestrator.md` (Step 2a recovery paragraph, lines 754-762)
- `tests/test_ui_auditor_charter.py` (helpers at lines 30-300, at b1fea39 and 1a49866)
- `tests/test_ui_auditor_charter_bites.py` (all)
- `.sisyphus/discovery/post-build-qa.md` (lifecycle line 149)
- `docs/reports/2026-12-30-0129-ui-auditor-agent-rereview-3.md`
- `agents/reviewer.md`
- PR 309 body (`gh pr view 309`)
- `~/.claude/memory/repo/nescio-ai/` (`MEMORY.md` index, `pure-move-claims-need-content-proof.md`, `module-gate-ack-belongs-in-the-pr-body-upfront.md`, `hooks-siblings-are-two-module-objects.md`)
