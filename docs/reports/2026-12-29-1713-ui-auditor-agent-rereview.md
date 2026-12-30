# QA Audit Report: UI auditor agent (`ui-auditor` / `zeuxis`), PR B, re-review

**Date:** 2026-12-29
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-29-1650-ui-auditor-agent.md` (round 1, FAIL at e2f9ace). Commits since then: a48b8f7 ([docs]), 67f6eb3 ([fix]), b5753a3 ([test]), e6d4860 ([fix]), f5fbe7a ([chore], round-1 report). I also re-checked every round-1 finding, and ran the full CI suite at HEAD. Base `origin/main` (58a0916). Plan: `.sisyphus/plans/ui-auditor.md`.
**Commit:** f5fbe7adcbe302d6111b1ebd34b6b89926eb0522
**Tree:** 6ab8c734672d813892b78f6763f3c4fc0f304b63
**Verdict:** PASS_WITH_FINDINGS — the round-1 Major and all five round-1 Minors are fixed; two new Minors remain, one of them a Windows regression I reproduced
**Severity Summary:** 0 Critical | 0 Major | 2 Minor | 3 Info

## Executive Summary

The round-1 Major is fixed. On POSIX the identity is now `<pid>|<start time>` plus a check that the process group ID equals the PID. That pair survives the `setsid` → `sh` → server exec chain, and the orchestrator's recovery mirrors it, with `kill -KILL` escalation. The five round-1 Minors are fixed and pinned, each with a mutation test that bites. CI is green: unit 3177 OK (1 skipped), gen 153, site 49, harnesses 32, codex check, ruff, module gate and scrub.

One fix brought in a regression. The Windows start now runs `$W\start.cmd` through an unquoted `-ArgumentList` element. If the scratch path contains a space, `cmd.exe` splits it and the server never starts. I reproduced this. It fails safe (`BLOCKED` after the readiness timeout), so it is Minor. A second Minor: the new POSIX group check compares raw `ps -o pgid=` output, which is padded, against `$P`. If that comparison runs straight after start, it can also race `setsid`.

## Findings

### [MINOR] Windows start breaks when the scratch path contains a space (regression from the `start.cmd` change)

**Category:** Regression
**File(s):** `agents/ui-auditor.md:106`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
67f6eb3 replaced the inline `'<command>'` with the path of a script file. That path is passed as a bare `-ArgumentList` element. Windows PowerShell's `Start-Process` joins `ArgumentList` elements with spaces and does not quote them. So `cmd.exe` receives `/c C:\Users\John Doe\AppData\Local\Temp\tmp.X\start.cmd`, runs `C:\Users\John`, and fails. In Git Bash, `mktemp -d` resolves to `%TEMP%` under the user profile, so any Windows account name with a space triggers this, as does a `TMPDIR` with a space. The old form had no path in `ArgumentList`, so this is new.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:106`: `` powershell.exe -NoProfile -Command "(Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','$W\start.cmd' -WorkingDirectory '$T' -RedirectStandardOutput '$W\server.out' -RedirectStandardError '$W\server.err' -PassThru -WindowStyle Hidden).Id | Set-Content -Encoding ascii '$W\root.pid'" </dev/null >/dev/null 2>&1 ``

I ran this exact invocation in a fresh `mktemp -d` on this host, which I have since removed. The `start.cmd` only wrote a marker file.
- Directory with a space (`…\tmp.X\a b`): no marker, and `server.err` held `Der Befehl "C:\Users\…\tmp.X\a" ist entweder falsch geschrieben oder konnte nicht gefunden werden.`
- Same directory, with the element quoted as `'\"$W\start.cmd\"'`: marker written, `server.err` empty.
- Control directory without a space, unquoted: marker written.

**Impact:**
On such machines Mode 1 and Mode 2 can never start a server. Each run waits for the two-minute readiness timeout, then returns `BLOCKED` with the `cmd` error in the log tail. Nothing is leaked or wrongly killed: the root `cmd.exe` has already exited, so the identity check reports a stale PID.

**Reproduction Steps:**
1. In Git Bash: `D=$(mktemp -d); mkdir "$D/a b"`. Put a one-line `start.cmd` in `"$D/a b"`.
2. Run the charter's line with `W=$(cygpath -w "$D/a b")`.
3. Expected: `start.cmd` runs. Actual: `cmd` reports that `…\a` is not found.

**Recommended Fix:**
Quote the path inside the element: `-ArgumentList '/c','\"$W\start.cmd\"'`. I verified that this works with a space in the path. Update the pin in `_assert_windows_start_detached` (`assertIn(r"'$W\start.cmd'", line)`) to match, and add a mutation test that drops the quotes.

---

### [MINOR] The POSIX group check compares padded `ps` output with `$P`, and can race `setsid` if run straight after start

**Category:** Bug
**File(s):** `agents/ui-auditor.md:111-112`, `agents/ui-auditor.md:129-131`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
The charter states the group check as a comparison: "If `ps -o pgid= -p $P` is not `$P`". At verify time it says "`ps -o pgid=` must also still equal the PID". procps and BSD `ps` right-align numeric columns, so `ps -o pgid= -p 1234` prints ` 1234` or wider, with leading blanks. A literal string comparison, `[ "$(ps -o pgid= -p $P)" = "$P" ]`, is therefore false for a correct group:
- At start, the agent kills its server and returns `BLOCKED`, which is loud.
- At stop, the agent declares the PID stale and does not kill. The server leaks, which is the round-1 failure mode again.

Separately, under `setsid` the child calls `setsid()` only after it execs the `setsid` binary. Until then its PGID is the shell's. A group check run in the same call straight after `&` races that window. With `set -m` there is no race, because bash calls `setpgid` on both sides of the fork. The charter does not say when to run the start check.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:111`: `` control) gives the same group. If `ps -o pgid= -p $P` is not `$P`, `kill -TERM $P` ``
`agents/ui-auditor.md:112`: `` and return `BLOCKED`. ``
`agents/ui-auditor.md:130`: `` file and compare it with `server.pid`; elsewhere `ps -o pgid=` must also still equal ``
`agents/ui-auditor.md:114`: `` L=; command -v setsid >/dev/null && L=setsid || set -m `` (the snippet records `lstart` but shows no group comparison)

The padding and the exec-then-`setsid()` order are documented `ps(1)` and util-linux `setsid(1)` behaviour. I could not run them here, because Git Bash's `ps` has no `-o` and the only WSL distro is Docker's VM. That is why this is `[INFERRED]`.

**Impact:**
An agent that compares the strings literally either blocks every POSIX run or leaks the server at stop. An agent that trims whitespace, which is likely, is unaffected. The race costs at most a rare spurious `BLOCKED`.

**Reproduction Steps:**
1. On Linux: `sleep 60 & P=$!; [ "$(ps -o pgid= -p $P)" = "$P" ] && echo match || echo mismatch`. Expect `mismatch` for a short PID because of the padding (`set -m` first, so that the group really is `$P`).
2. Expected per the charter's intent: `match`.

**Recommended Fix:**
Put the comparison in the snippet so that it is not left to interpretation, for example `G=$(ps -o pgid= -p $P | tr -d ' ')`. Say that the start-time group check runs after the readiness poll, or after a short `sleep 1`, not immediately after `&`. Pin the trimmed form.

---

### [INFO] POSIX lifecycle still not exercised on a real util-linux or macOS shell

**Category:** Bug
**File(s):** `agents/ui-auditor.md:113-117`
**Confidence:** [UNVERIFIED]
**Status:** New

**Description:**
The brief states this as a known gap. In my view it is acceptable for v1, but it should be named in the PR body. The open questions are these:
- whether `set -m` in the Bash tool's non-interactive shell prints any job-control warnings without a TTY;
- how zsh, the default login shell on macOS, handles `set -m` and an empty unquoted `$L` (zsh drops empty words, so the snippet should still work);
- whether macOS `ps -o lstart=` output is stable between the two reads.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:114-116`: `` L=; command -v setsid >/dev/null && L=setsid || set -m `` / `` $L sh "$SCRATCH/start.sh" >"$SCRATCH/server.out" 2>&1 </dev/null & `` / `` P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid" ``

**Recommended Fix:**
One smoke run on a Linux box and on a Mac: start, record, verify, stop, and confirm the port is free. Until then, keep the caveat in the PR body. This would resolve the finding above too.

---

### [INFO] ARIA snapshots may capture typed test-account values

**Category:** Security
**File(s):** `agents/ui-auditor.md:156`
**Confidence:** [UNVERIFIED]
**Status:** Open

**Description:**
Not addressed. The caller says this is by design. I agree it does not block: the account is a synthetic test account, and the store is untracked. The rule "credentials never go into the store" still has no counterpart for snapshots, though. To resolve this, check whether Playwright's `ariaSnapshot` emits the value of an `input[type=password]`.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:156`: `` - Take an `ariaSnapshot` of each screen and save it in the run directory; flag ``

**Recommended Fix:**
Take snapshots before credentials are typed, or after the auth screen is left. This needs one clause, which fits the 260-line budget (the charter is at 259).

---

### [INFO] Record the plan amendments in the PR body

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:118-128`, `agents/orchestrator.md:730`
**Confidence:** [VERIFIED]
**Status:** Open

**Description:**
The round-1 item still stands, because no PR exists yet. There is now one more deviation from the plan's wording. The gate in B4.1 was specified as a question ("Did this change touch user-facing UI…?", following the librarian gate's block-quoted form). It is now a statement, rewritten to save lines. The meaning is unchanged. Orchestrator growth is +39 lines: that meets B4's "under 40", but not the plan Context's "stays under 30".

**Evidence:**
At f5fbe7a, `agents/orchestrator.md:730`: `` Gate: the change touched user-facing UI in a repo with a runnable front end. If not, skip ``
`module_gate.py`: `` agents/orchestrator.md  [small]  996 -> 1035 lines (+39 net, tripwire 600, growth limit +150) ``

**Recommended Fix:**
In the PR body, list the following: the identity gate and the no-absolute-path rule as deliberate amendments; the gate rewording; the +39 lines against the two caps in the plan; and the untested POSIX path.

---

### [MAJOR] POSIX identity check recorded `comm` from mid-way through an exec chain (round 1)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:113-131`, `agents/orchestrator.md:754-761`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The POSIX identity no longer includes a process name. It is `<pid>|<start time>`, recorded in the same call as the start, plus a check that the PGID equals the PID, at start and again before any kill. The orchestrator's recovery uses the same pair and escalates TERM to KILL. The pins were rewritten. `comm` is now excluded from `PS_IDENTITY_FIELDS`, and mutation tests confirm that putting a name back, or dropping the PGID, fails. The residual comparison detail is the new Minor above.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:116`: `` P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid" ``
`agents/ui-auditor.md:126`: `` Elsewhere the name is not stable (`setsid`, `sh` and the server binary exec one ``
`agents/ui-auditor.md:128`: `` Start call) plus a group ID equal to the PID. ``
`agents/orchestrator.md:758`: `` Win32_Process`); on POSIX, the same start time and a process group ID equal to the PID ``
`agents/orchestrator.md:760`: `` Windows; elsewhere `kill -TERM -- -<pid>`, then `kill -KILL -- -<pid>` if it survives). On a ``
`tests/test_ui_auditor_charter.py`: `` PS_IDENTITY_FIELDS = {"pid", "lstart", "pgid"} ``

**Recommended Fix:**
None beyond the new Minor.

---

### [MINOR] macOS had no `setsid` fallback (round 1)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:110-114`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The charter now falls back to `set -m` when `setsid` is missing. e6d4860 initialises `L=` first, so an inherited `L` cannot leak in. On macOS the identity no longer reads `comm`, so the full-path concern from round 1 is gone.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:114`: `` L=; command -v setsid >/dev/null && L=setsid || set -m ``

---

### [MINOR] Orchestrator recovery did not say which run directory to read (round 1)

**Category:** Bug
**File(s):** `agents/orchestrator.md:754-756`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
Recovery now reads the run that the dispatch's return names, falling back to the newest run created by this dispatch, and never an older one. The charter's reply names the store run (`agents/ui-auditor.md:258`). The rule is pinned, with a mutation test.

**Evidence:**
At f5fbe7a, `agents/orchestrator.md:755`: `` `<common-dir>/nescio-qa/ui/` that this dispatch's return names (else the newest it created), ``
`agents/orchestrator.md:756`: `` never an older run. Its line is `<pid>|<start>|<name>` (POSIX: `<pid>|<start>`). PIDs get reused, so ``

---

### [MINOR] Docs said "only verified findings become fixes" (round 1)

**Category:** Maintainability
**File(s):** `docs_site/gen_lifecycle.py:225`, `docs_site/docs/lifecycle.md:86`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The wording now matches the routing. The edit is net-zero in lines, and the generated page is in sync: the `test_gen_*` suite (153) is green. The summary still omits "Critical and Major" and the `approximate` carve-out, which is acceptable for a lifecycle summary.

**Evidence:**
At f5fbe7a, `docs_site/gen_lifecycle.py:225`: `playtests it against the design; verified or inferred findings become fixes (the rest go to you), in at most two rounds.`

---

### [MINOR] Stdout detach, "never by port owner" and cleanup on every exit path were unpinned (round 1)

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
All three rules are now pinned. `LifecycleRulesBiteTest` holds in-memory mutation tests showing that each pin fails when its rule is removed. The new `set -m` fallback, the record-in-the-start-call rule and the start-time group check are pinned the same way. I ran the class: 73 tests in the charter and collision modules pass.

**Evidence:**
At f5fbe7a, `tests/test_ui_auditor_charter.py`: `` case.assertTrue(line.rstrip().endswith("</dev/null >/dev/null 2>&1"), line) ``; `` case.assertRegex(flat, r"(?i)never by process name and never by port owner") ``; `` case.assertIn("`BLOCKED` included", rule) ``

---

### [MINOR] Orchestrator growth exceeded the plan's cap (round 1)

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:728-762`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
Net growth is now +39, which meets B4's "Net growth is under 40 lines". The plan Context's tighter "stays under 30" is still not met. I have moved that to the PR-body INFO above.

**Evidence:**
`module_gate.py` at f5fbe7a: `` agents/orchestrator.md  [small]  996 -> 1035 lines (+39 net, tripwire 600, growth limit +150) ``

---

### [INFO] Windows port pre-check could match the foreign-address column (round 1)

**Category:** Bug
**File(s):** `agents/ui-auditor.md:91-93`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The check now tests only `$2`, the local address, which also works with localised `netstat` headers. It still counts a leftover `TIME_WAIT` line on the port as "held". The post-stop rule at line 140 treats such a line as free, but the pre-check does not say so. A round-2 re-run within the TIME_WAIT window could therefore return `BLOCKED`. That is harmless and rare, because a fix round takes minutes.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:91`: `` 4. **Port.** Before starting, check the port is free (`netstat -ano | awk '$2 ~ /:<port>$/'` ``

---

### [INFO] `<command>` spliced into nested quoting (round 1)

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:100-101`, `agents/ui-auditor.md:108`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Description:**
The command is now written to `start.cmd` or `start.sh` in `$SCRATCH`. The Windows form of this fix introduced the space-in-path regression reported above.

**Evidence:**
At f5fbe7a, `agents/ui-auditor.md:101`: `` `<command>` to `$SCRATCH/start.cmd` and start that, which avoids nested-quote ``

---

### [INFO] `hooks.md` omitted the UI store (round 1)

**Category:** Maintainability
**File(s):** `docs_site/docs/hooks.md:329`
**Confidence:** [VERIFIED]
**Status:** Fixed

**Evidence:**
At f5fbe7a, `docs_site/docs/hooks.md:329`: `` | UI audit store | `<git-common-dir>/nescio-qa/ui/<YYYY-MM-DD-HHMM>-<topic>/` | Never; untracked; not read by the `pr_qa_gate` hook | Never pruned automatically; screenshots, pixel diffs, aria snapshots and `server.pid` written by `ui-auditor` | ``

---

## Plan Conformance

Only the rows that changed since round 1 are shown. All other rows stand as reported there.

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| B2.5 | R1 lifecycle, POSIX half | Met (two Minors: space-in-path on Windows, group-check comparison) | `agents/ui-auditor.md:99-143` |
| B2.9 | Charter under 260 lines | Met (259) | `wc -l agents/ui-auditor.md` |
| B4 | Gate question | Met in substance; reworded as a statement (INFO) | `agents/orchestrator.md:730` |
| B4 | `server.pid` recovery | Met | `agents/orchestrator.md:754-762` |
| B4 | Net growth under 40 lines | Met (+39); Context's "under 30" not met (INFO) | module gate output |
| B5 | Pins for lifecycle rules | Met | `tests/test_ui_auditor_charter.py` (`LifecycleRulesBiteTest`, POSIX pins) |
| B6 | Lifecycle prose accurate | Met | `docs_site/gen_lifecycle.py:225` |
| Success | All six CI checks green | Met | unit 3177 OK (1 skipped); gen 153; site 49; harnesses 32; codex check 0; ruff clean; module gate PASS; scrub clean |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Windows server start | Warning | Works when the scratch path has no space; fails safe when it has one (Minor above, reproduced) |
| Windows identity / kill gate | Pass | Unchanged three-field identity, now scoped to Windows (e6d4860) |
| POSIX identity / kill gate | Pass (by reading) | Fields are stable across exec; comparison detail is the Minor above; not live-tested (INFO) |
| Orchestrator recovery ↔ charter identity | Pass | Two-field POSIX and three-field Windows shapes are pinned on both sides (`test_recovery_posix_identity_matches_the_charters_two_fields`) |
| Removed orchestrator sentences | Pass | "Never capture a PID with `$(powershell …)`" was dropped from recovery. Recovery starts nothing, so a CIM query cannot inherit a pipe and hang. The charter keeps the rule where it matters. "The hook needs no verdict for it" was dropped; `docs/reports/` exemption still stated |
| `pr_qa_gate` / D12 exemption | Pass | Unchanged; the round-1 report under `docs/reports/` is exempt |
| Module tripwire | Pass | Gate PASS; orchestrator +39 against a growth limit of +150 |
| Scrub / no private names | Pass | `scrub_check.py` clean; the new report uses store-relative and basename paths only |
| Memory (brain) notes | Pass | `~/.claude/memory/repo/nescio-ai/` has no note on agent process lifecycles. `pure-move-claims-need-content-proof` does not apply (no moves) |

## Recommendations

1. **(Minor)** Quote the script path in the Windows `-ArgumentList` (`'\"$W\start.cmd\"'`, verified to work), and update the pin.
2. **(Minor)** Spell out the trimmed PGID comparison in the POSIX snippet, and run the start group check after readiness, not straight after `&`.
3. **(Info)** One live smoke on Linux and on macOS, or name the gap in the PR body. Cover ARIA snapshots in the credential rule. Treat `TIME_WAIT` as free in the pre-check too. List the plan amendments and the +39 lines in the PR body.

## Files Reviewed

`agents/reviewer.md`, `agents/ui-auditor.md` (full), `agents/orchestrator.md` (L80-95, L136-146, L722-770), `docs/reports/2026-12-29-1650-ui-auditor-agent.md`, `.sisyphus/plans/ui-auditor.md` (L78-84, L200-262), `tests/test_ui_auditor_charter.py` (diff e2f9ace..HEAD), `docs_site/gen_lifecycle.py` (L220-226), `docs_site/docs/lifecycle.md` (L84-87), `docs_site/docs/hooks.md` (L318-330), `scripts/record_qa_verdict.py` (L96-118), `hooks/qa_verdict_store.py` (parser signatures), `scripts/module_gate.py` (run), `scripts/scrub_check.py` (run), CI commands from `.github/workflows/tests.yml`, `~/.claude/memory/repo/nescio-ai/` (index).
