# QA Audit Report: UI auditor agent (`ui-auditor` / `zeuxis`), PR B

**Date:** 2026-12-29
**Auditor:** Reviewer
**Scope:** Branch `feat/ui-auditor-agent`, `origin/main` (58a0916) `...HEAD` (e2f9ace): cab36bc, 2ec2e09, 82df44a ([impl]); 9f02f97, c98b9c1 ([test]); 92b7206 ([docs]); 29ec454 ([fix]); e2f9ace ([chore]). Audited against `.sisyphus/plans/ui-auditor.md` (B2–B6, R1–R5) and the "PR B refresh" section of `.sisyphus/discovery/post-build-qa.md`.
**Commit:** e2f9aceabb72db0ec6f37b97458b2c21d6ca78d8
**Tree:** 5ec7e628bc41612db8d7fc5f62d75d8367316937
**Verdict:** FAIL — one Major `[INFERRED]` finding: on Linux and macOS the server identity check will often not match, so the agent will not kill its own dev server
**Severity Summary:** 0 Critical | 1 Major | 5 Minor | 5 Info

## Executive Summary

The Windows path is sound. All six CI checks are green, and so is the module gate. The theme round-trips cleanly (`ui-auditor.md` ↔ `zeuxis.md`, byte-identical after the return trip). The roster counts in the README and docs add up (6 edit + 4 write-only + 8 read-only = 18). The privacy and write-only carve-out rules are present and pinned. Plan B2–B6 are delivered almost exactly as written.

The defect is in the POSIX half of the process lifecycle, which the live smoke never ran. Fix commit 29ec454 made every kill depend on an exact match of `<pid>|<start time>|<process name>`. On POSIX, `$!` names a process that execs `setsid`, then `sh`, then the server command (and npm/node may retitle themselves). The `comm=` field the agent records right after start is very likely not the `comm=` it reads at stop time. The mismatch is treated as a stale PID: nothing is killed, the server leaks, and the next Step 2a fix round finds the port held and returns `BLOCKED`. The orchestrator's recovery path has the same gate, so it cannot clean up either.

## Findings

### [MAJOR] POSIX identity check records `comm` from mid-way through an exec chain, so the agent will often refuse to kill its own server

**Category:** Bug
**File(s):** `agents/ui-auditor.md:106-122`, `agents/orchestrator.md:758-762`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
On POSIX the server starts as `setsid sh -c '<command>' … &`, and the agent records `$!`. That PID passes through a chain of `execve` calls without changing number: the forked shell (`comm` = `bash`), then `setsid`, then `sh`. `sh -c` (bash and dash both do this) then execs the last simple command: `npm` → `env` → `node`. npm also sets `process.title`, which renames `comm` again on Linux. Bash tool calls do not share shell state, so `$!` has to be used in the same command that started the server. The natural reading of "then record `$!`" plus "Record it. Before the first flow runs" is therefore `echo "$!|$(ps -o lstart= -p $!)|$(ps -o comm= -p $!)"` straight after the `&`. That captures an intermediate `comm`. At stop time, "Kill only on an exact match" compares it with the settled `comm`. That is a mismatch, so the PID is declared stale: "do not kill". Start time (`lstart`) survives `exec` and is not the problem. The process name is.

Windows is not affected: the root is `cmd.exe /c …`, and Windows has no `exec`, so `Name` is stable. That is why the Windows-only live smoke passed.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:106`: `` - **Start, elsewhere.** `setsid sh -c '<command>' >"$SCRATCH/server.out" 2>&1 </dev/null &` ``
`agents/ui-auditor.md:107`: `` then record `$!`; it leads a new process group. ``
`agents/ui-auditor.md:108`: `` - **Record it.** Before the first flow runs, write the PID and its identity to ``
`agents/ui-auditor.md:111`: `` The identity is `<pid>|<start time>|<process name>`, never the command line. ``
`agents/ui-auditor.md:118`: `` `echo "<pid>|$(ps -o lstart= -p <pid>)|$(ps -o comm= -p <pid>)"`. ``
`agents/ui-auditor.md:120`: `` file and compare it with `server.pid`. Kill only on an exact match. On a mismatch ``
`agents/ui-auditor.md:121`: `` or a missing process, the PID is stale: do not kill, report it, and check only ``
`agents/ui-auditor.md:123`: `` - **Wait for readiness.** Poll the URL until it answers, up to two minutes. If it `` (this comes after "Record it", so the name is recorded before the process has settled)
Orchestrator recovery, `agents/orchestrator.md:760-761`: `` still shows the same start time and name (`Get-CimInstance Win32_Process`, or `ps -o `` / `` lstart=,comm=`); PIDs get reused. Then kill that tree ``

**Impact:**
On Linux/macOS the dev server (and its process group) will often outlive the run. The Cleanup section reports a "stale PID" and a held port. Step 2a re-runs `ui-auditor` after fixes, at most 2 rounds. Charter `agents/ui-auditor.md:92`, "If it is held, return `BLOCKED`", then blocks that re-run on the same port. The orchestrator's recovery uses the same name check, so it kills nothing either. The user has to find the process and kill it by hand. Nothing gets killed that should not be: the failure is safe, but it is a leak.

**Reproduction Steps:**
1. On Linux, in a non-interactive bash: `setsid sh -c 'npx --yes http-server -p 8099' >/tmp/o 2>&1 </dev/null & P=$!; echo "$P|$(ps -o lstart= -p $P)|$(ps -o comm= -p $P)"`.
2. A few seconds later: `echo "$P|$(ps -o lstart= -p $P)|$(ps -o comm= -p $P)"`.
3. Expected (per the charter's intent): identical lines. Likely actual: the first line shows `bash`/`setsid`/`sh`/`npm` and the second shows `node` or the npm title. The charter then says "do not kill".
I did not run this. No general-purpose Linux userland is available on this host (only the `docker-desktop` WSL distro), so this stays `[INFERRED]`.

**Recommended Fix:**
On POSIX, identify the run by `<pid>|<lstart>` plus a process-group check (`ps -o pgid= -p <pid>` equals `<pid>`), and drop `comm`. `lstart` and the PGID are both stable across `exec`, and a reused PID will not match the same start second and still lead its own group. If a name must stay, record it only after the readiness poll succeeds, and compare start time plus PGID only. Keep the Windows `Name` field, which is stable. Mirror the change in the orchestrator recovery paragraph. That paragraph should also escalate to `kill -KILL -- -<pid>` the way the charter does: it currently stops at `kill -TERM`. Pin the POSIX identity fields in `tests/test_ui_auditor_charter.py`.

---

### [MINOR] macOS has no `setsid`, so the POSIX start command fails there

**Category:** Bug
**File(s):** `agents/ui-auditor.md:106`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
The "elsewhere" branch hard-codes `setsid`. That is a util-linux binary and does not ship with macOS. On a Mac the backgrounded command exits 127, `$!` names a dead process, and the readiness poll times out. The run then ends `BLOCKED` unless the agent improvises (`set -m`, `perl -e 'setpgrp…'`, `python -c 'os.setsid()…'`). Plan B2.5 says "`setsid` / a new process group", so this follows the plan, but the charter gives no fallback.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:106`: `` - **Start, elsewhere.** `setsid sh -c '<command>' >"$SCRATCH/server.out" 2>&1 </dev/null &` ``
Fact from outside the repo (not quotable here): macOS ships no `setsid(1)`. On this host, Git Bash has none either (`which setsid` → not found), but the Windows branch does not use it.

**Impact:**
Mode 1 and Mode 2 cannot run on macOS as written, which is a common Claude Code platform.

**Reproduction Steps:**
1. On macOS: `setsid sh -c 'sleep 5' &` → `setsid: command not found`.

**Recommended Fix:**
Add a fallback that needs no extra install, e.g. `command -v setsid >/dev/null || …` falling back to `set -m; sh -c '<command>' … &` (with job control on, a background job gets its own process group, and `$!` is its leader). Also state that `ps -o comm=` on macOS prints the full executable path. That path must not reach the report's Cleanup line, by the charter's own no-absolute-path rule.

---

### [MINOR] Orchestrator recovery does not say which run directory's `server.pid` to read

**Category:** Bug
**File(s):** `agents/orchestrator.md:758-759`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
Recovery is triggered by "No Cleanup section in the report", which includes the case where there is no report at all because the agent died. It then reads `server.pid` from "the run directory" under `<common-dir>/nescio-qa/ui/`. That store is never pruned (R4), so it holds every earlier run. When there is no report there is no `**Store run:**` header and no reply naming the run, and the orchestrator is not told how to pick the right directory (e.g. the newest one created since dispatch).

**Evidence:**
At e2f9ace, `agents/orchestrator.md:758`: `` No Cleanup section in the report: read `server.pid` from the run directory under ``
`agents/orchestrator.md:759`: `` `<common-dir>/nescio-qa/ui/`. Its line is `<pid>|<start>|<name>`: kill only if that PID ``
`agents/ui-auditor.md:38`: `` never delete earlier runs from the store, because retention is not yours to decide. ``

**Impact:**
The orchestrator may check an older run's `server.pid`. The identity gate prevents a wrong kill, but the dead run's server is not recovered.

**Reproduction Steps:**
1. Run Step 2a twice, so two run directories exist.
2. Kill the second `ui-auditor` mid-run, before it writes a report.
3. Recovery has no rule for choosing between the two directories.

**Recommended Fix:**
Say "the newest run directory created after this dispatch (the report's `**Store run:**` when there is one)". Or have the agent print the run directory to the caller as soon as it creates it.

---

### [MINOR] Docs say "only verified findings become fixes"; the routing also sends inferred ones

**Category:** Maintainability
**File(s):** `docs_site/gen_lifecycle.py:225`, `docs_site/docs/lifecycle.md:86`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The published lifecycle prose narrows the routing rule. Step 2a turns `[VERIFIED]` **and** `[INFERRED]` Critical/Major findings into builder tasks.

**Evidence:**
At e2f9ace, `docs_site/gen_lifecycle.py:225`: `playtests it against the design; only verified findings become fixes, in at most two rounds.`
`agents/orchestrator.md:753`: `` `[VERIFIED]`/`[INFERRED]` Critical and Major findings become `builder` fix tasks ``

**Impact:**
A reader expects `[INFERRED]` UI findings to come to them at Step 3, not to be fixed automatically.

**Reproduction Steps:**
1. Read `docs_site/docs/lifecycle.md` VERIFY, then the orchestrator's Step 2a. Expected: the same rule. Actual: different rules.

**Recommended Fix:**
For example, "only measured findings (verified or inferred, Critical or Major) become fixes". Keep the edit net-zero in lines, regenerate `lifecycle.md`, and update the section digest in `docs_site/test_gen_lifecycle.py` if one is pinned.

---

### [MINOR] Three load-bearing lifecycle rules are unpinned: stdout detach, "never by port owner", cleanup on every exit path

**Category:** Maintainability
**File(s):** `tests/test_ui_auditor_charter.py:236`, `tests/test_ui_auditor_charter.py:248`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
Three rules carry the lifecycle but are not pinned. The Windows start test pins only stdin detach (`</dev/null`). What actually prevents the hang is `>/dev/null 2>&1`: PowerShell's stdout handle is inherited by the server through `Start-Process`, and the Bash tool waits for that pipe to close. "Never by port owner" is not pinned either, and neither is "Stop the server and remove `$SCRATCH` on every exit path, `BLOCKED` included". I checked this with an in-memory mutation of the loaded charter text (no file written). I removed `>/dev/null 2>&1`, `, never by port owner` and the every-exit-path bullet. All 24 `UiAuditorCharterTest` tests still pass.

**Evidence:**
At e2f9ace, `tests/test_ui_auditor_charter.py:236`: `        self.assertIn("</dev/null", line)`
`tests/test_ui_auditor_charter.py:248`: `        self.assertRegex(self.lifecycle, r"(?i)never by process name")`
`agents/ui-auditor.md:131`: `` - Kill only that PID's tree, never by process name and never by port owner. If the ``
`agents/ui-auditor.md:133`: `` - Stop the server and remove `$SCRATCH` on every exit path, `BLOCKED` included. ``

**Impact:**
A later edit that drops one of these rules (for example, trimming the long start line) brings back the hang the brief documents, or a kill-by-port, or a leaked server on the `BLOCKED` path, and CI stays green.

**Reproduction Steps:**
1. Load `UiAuditorCharterTest`, apply the three removals to `lifecycle`/`text`, and run the class. Expected: failures. Actual: 24 OK.

**Recommended Fix:**
Add `assertIn(">/dev/null 2>&1", line)` to the start test, `never by port owner` to `test_never_kills_by_process_name`, and a pin for the every-exit-path cleanup bullet.

---

### [MINOR] Orchestrator growth exceeds the plan's limit (+41 lines against "under 40" / "under 30")

**Category:** Maintainability
**File(s):** `agents/orchestrator.md:729-764`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The plan caps orchestrator growth twice: Context says "growth stays under 30 lines", and B4 says "Net growth is under 40 lines". The delivered net growth is +41 (995 → 1036). The extra comes mostly from the identity-recovery sentence added in 29ec454. `module_gate.py` passes (growth limit +150), so this is a plan deviation and not a CI failure. Line 763 is also far past the file's wrap width.

**Evidence:**
`git diff --stat origin/main...HEAD`: `agents/orchestrator.md | 41 ++` ; module gate output: `agents/orchestrator.md  [small]  996 -> 1037 lines (+41 net …)`
Plan, `.sisyphus/plans/ui-auditor.md:255`: `Net growth is under 40 lines:`

**Impact:**
The charter is already the largest single prompt (1036 lines, accepted over the 600 tripwire). The plan's cap exists to keep its growth small.

**Reproduction Steps:**
1. `git diff --stat origin/main...HEAD -- agents/orchestrator.md`.

**Recommended Fix:**
Tighten the recovery paragraph, for example by pointing at the charter's Process Lifecycle section instead of restating the commands. Or record in the PR body that the plan's cap was knowingly exceeded by the 29ec454 safety fix.

---

### [INFO] Windows port pre-check can match the foreign-address column

**Category:** Bug
**File(s):** `agents/ui-auditor.md:91`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
`netstat -ano | grep ":<port> "` also matches lines where `<port>` is the remote port of an unrelated outbound connection. Such a line produces a false "held", and the run returns `BLOCKED`. This fails safe and is rare with a dedicated port.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:91`: `` 4. **Port.** Before starting, check the port is free (`netstat -ano | grep ":<port> "` ``

**Reproduction Steps:**
1. Hold an outbound connection to any host on port N, then run the check for port N.

**Recommended Fix:**
Match `LISTENING` lines whose local address ends in `:<port>`.

---

### [INFO] `<command>` is spliced into nested quoting with no stated escaping rule

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:104`, `agents/ui-auditor.md:106`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
On Windows, `<command>` sits inside a PowerShell single-quoted string, inside a bash double-quoted string. On POSIX it sits inside `sh -c '…'`. A command containing `'`, `"` or `$` breaks the quoting or expands early. The command comes from the orchestrator or user (trusted), so this is about getting it right, not an injection risk.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:104`: `` powershell.exe -NoProfile -Command "(Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','<command>' … ``

**Reproduction Steps:**
1. Hand the agent `npm run dev -- --host "0.0.0.0"`.

**Recommended Fix:**
Tell the agent to write the command to a `.cmd`/`.sh` file in `$SCRATCH` and start that file.

---

### [INFO] ARIA snapshots may capture typed test-account values

**Category:** Security
**File(s):** `agents/ui-auditor.md:146`
**Confidence:** [UNVERIFIED]
**Status:** New

**Description:**
`ariaSnapshot` output includes textbox values. A snapshot taken on a filled login screen may put the test-account e-mail, and possibly the password, into the store. That would contradict "never go into the store". Screenshots have a masking rule; ARIA snapshots have none. To resolve this, check whether Playwright omits `type=password` values from `ariaSnapshot`.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:146`: `` - Take an `ariaSnapshot` of each screen and save it in the run directory; flag ``

**Recommended Fix:**
Say to take snapshots before typing credentials or after leaving the auth screen. Or apply the redaction rule to saved snapshots.

---

### [INFO] Beneficial changes the plan did not ask for

**Category:** Maintainability
**File(s):** `agents/ui-auditor.md:108-122`, `agents/ui-auditor.md:70-73`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
29ec454 added two things the plan did not specify: the `<pid>|<start>|<name>` identity gate (motivated by Windows reusing a killed PID for `msedge.exe` during the smoke) and the no-absolute-path rule for reports. Both are sound on Windows and justified by evidence from the smoke, so I have not raised them to Minor. The POSIX half of the identity gate is the Major above.

**Evidence:**
At e2f9ace, `agents/ui-auditor.md:110`: `` that dies mid-way. A PID alone is not safe: Windows reuses them within minutes. ``

**Recommended Fix:**
Record both in the PR body as deliberate plan amendments.

---

### [INFO] `hooks.md` "Where the data lives" omits the new `nescio-qa/ui/` store

**Category:** Maintainability
**File(s):** `docs_site/docs/hooks.md:326-328`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The table lists every other untracked artefact under `<git-common-dir>/nescio-qa/`, but not the screenshot store. The store grows without bound because retention is scoped out. The README mentions it, but this table is where a user looks for what to clean up.

**Evidence:**
At e2f9ace, `docs_site/docs/hooks.md:326`: `` | QA verdict records | `<git-common-dir>/nescio-qa/<tree>.json` | Never; shared by all worktrees of a repo | Kept; a record is looked up by tree, so a changed tree needs a new one | ``

**Recommended Fix:**
Add a row: `<git-common-dir>/nescio-qa/ui/<run>/` | Never | Kept until you delete it (no pruning in v1).

---

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| B2.1 | Frontmatter: name, description ≥40 chars ending in the "Distinct from…" clause, opus-5-5, effort medium, tools `Read, Write, Bash, Grep, Glob` | Met | `agents/ui-auditor.md:2-6`; `UiAuditorFrontmatterTest` green |
| B2.2 | Hard file boundary names "report"; shell boundary copied; 4 write-only carve-outs as separate sentences; only deletion is own `mktemp -d` | Met | `agents/ui-auditor.md:15`, `:22-30`, `:32-38` |
| B2.3 | Required inputs plus `BLOCKED`; as-is URL only on localhost or a stated sandbox | Met | `agents/ui-auditor.md:44-54` |
| B2.4 | Privacy: synthetic seed, credentials kept out, query/fragment strip, token redaction, store-relative links, no prune | Met | `agents/ui-auditor.md:58-73` |
| B2.5 | Setup: no product `npm install`, scratch install, version check, provenance, R1 lifecycle | Partial | Windows path Met (`:98-105`, `:125-126`). POSIX path present but defective (Major; macOS Minor) |
| B2.6 | Mode 1 playtest items | Met | `agents/ui-auditor.md:137-147` |
| B2.7 | Mode 2: measure first, screenshot settings, pixelmatch 0.1, same-size, `approximate` | Met | `agents/ui-auditor.md:151-165` |
| B2.8 | Report: DB1–DB3, sections Playtest / Design Fidelity table / Artifacts / Cleanup | Met | `agents/ui-auditor.md:169-240` |
| B2.9 | Under 260 lines | Met | 249 lines |
| B3 | PAIRS, rationale, WRITE_BOUNDED, BOUNDARY_SCOPE_TERMS, SHELL_BOUNDED, docstring | Met | `scripts/_crew_common.py` diff; 408 lines (< 600) |
| B3 | Pins, count literals, stale comments, index "seventeen", agents.md regen, THEMED_AGENTS = 12 | Met | diffs in the `tests/` and `docs_site/` files; all suites green |
| B3 | Codex exclude, catalog Verify bucket, diagram group + SVG | Met | `harnesses/codex/mapping.toml`, `docs_site/catalog_groups.py`, `brand/make_diagrams.py`, SVG; `gen_codex_agents.py --check` exit 0 |
| B3 | Theme round-trip in a `mktemp -d` copy | Met | My run: philosophers → `zeuxis.md`, dispatch `subagent_type: "zeuxis"`; functional → `diff -r` identical |
| B4 | `### Step 2a: UI Audit` between Step 1 commit and Step 2; gate; inputs; Figma capture + quota fallback; images with width/DPR; synthetic seed | Met | `agents/orchestrator.md:729-739` |
| B4 | Confidence routing, re-run Step 1, max 2 rounds, `server.pid` recovery, report exempt | Met (recovery underspecified: Minor) | `agents/orchestrator.md:753-764` |
| B4 | DISCOVER line; Step 3 line | Met | `agents/orchestrator.md:144-145`, `:804` |
| B4 | Net growth under 40 lines | Missing (+41) | Minor finding |
| B5 | Charter pins (tools, model, inputs, npm, lifecycle, mktemp, store, privacy, carve-outs/no prune, approximate, same-size, no recorder) | Met (3 rules unpinned: Minor) | `tests/test_ui_auditor_charter.py` |
| B5 | Orchestrator pins; collision guard proven on `ui-reviewer`; via `themed_name` | Met | `tests/test_ui_auditor_charter.py:323-401`; `tests/test_roster_name_collisions.py` |
| B6 | README agent/theme/boundary/Codex notes; Figma fallback, privacy, scope-outs | Met | README diff |
| B6 | docs_site agent + lifecycle + VERIFY mention; `gen_lifecycle.py` net-zero | Met (+6/−6; wording inaccuracy: Minor) | `docs_site/gen_lifecycle.py:220-225` |
| R1 | Windows lifecycle | Met | `agents/ui-auditor.md:98-133` |
| R2 | Step 2a loop | Met | `agents/orchestrator.md:753-756` |
| R3 | Captured-data privacy | Met | `agents/ui-auditor.md:58-73`, `:44-47` |
| R4 | Prune dropped; carve-outs write-only | Met | `agents/ui-auditor.md:32-38`; `test_no_prune_or_retention_deletion_instruction` |
| R5 | Live smoke | Not re-run by me | Reported by the caller (button `[VERIFIED]`, heading not flagged, 5-process tree killed, port free, repo clean); Windows only |
| Success | All six CI checks green | Met | unit 3161 OK (1 skipped); gen 153 OK; site 49 OK; harnesses 32 OK; codex check 0; ruff clean |
| Success | PR body explains the one-pass-behind themed sync | N/A | No PR yet |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| `pr_qa_gate` / D12 exemption | Pass | `docs/reports/*.md` and `.sisyphus/design/` are exempt under `qa_verdict_store.is_exempt`. The recorder's dirty check ignores them. Dev-server caches are filtered out by `--base` (`_changed_paths`) |
| `nescio-qa` store sharing | Pass | Nothing iterates the store directory, so a `ui/` subdirectory cannot confuse the verdict lookup (`<tree>.json`) or the override log |
| Theme renames (`-` word boundary) | Pass | Collision guard green on both themes. Round-trip identical. `ui-auditor` contains no other roster name |
| Roster counts in README/docs | Pass | 18 definitions = 6 edit + 4 write-only + 8 read-only; "seventeen specialists" + orchestrator; 10 pairs / 12 renamed files |
| Module tripwire (600) | Pass | `module_gate.py`: PASS. Over-tripwire files grew by at most +41 against a limit of +150 |
| Windows PID/CRLF handling | Pass | I checked that Git Bash `$(cat root.pid)` strips the CRLF from a PowerShell `Set-Content -Encoding ascii` file (length 4 for `4242`) |
| Memory (brain) notes | Pass | The repo's notes don't cover agent lifecycles. The module-gate note does not apply because the gate passes without an ack |

## Recommendations

1. **(Major)** Change the POSIX identity to `<pid>|<lstart>` plus a PGID check, drop `comm`, and mirror the change in the orchestrator recovery (with `kill -KILL` escalation). Pin it.
2. **(Minor)** Give macOS a `setsid` fallback (`set -m`).
3. **(Minor)** Say how recovery picks the run directory.
4. **(Minor)** Pin stdout detach, "never by port owner" and cleanup on every exit path.
5. **(Minor)** Fix the lifecycle prose ("verified or inferred"), keeping it net-zero in lines.
6. **(Minor)** Trim the recovery paragraph back under the plan's cap, or record the overrun in the PR body.
7. **(Info)** Tighten the port grep, run the command from a script file, cover ARIA snapshots in the credential rule, and add the store row to `hooks.md`.

## Files Reviewed

`agents/ui-auditor.md`, `agents/orchestrator.md` (L130-150, L700-810), `agents/reviewer.md`, `.sisyphus/plans/ui-auditor.md`, `.sisyphus/discovery/post-build-qa.md` (PR B refresh), `scripts/_crew_common.py` (diff), `scripts/apply_theme.py` (diff + run), `scripts/sync_from_upstream.py` (diff, L20-80), `scripts/record_qa_verdict.py` (L60-110), `scripts/module_gate.py` (run), `hooks/qa_verdict_store.py` (L28-55), `harnesses/codex/mapping.toml`, `harnesses/codex/README.md`, `brand/make_diagrams.py` (diff), `docs_site/catalog_groups.py`, `docs_site/gen_lifecycle.py`, `docs_site/docs/{agents,index,lifecycle,outside-claude-code,hooks}.md`, `docs_site/test_gen_catalog.py`, `docs_site/test_gen_theme.py`, `tests/test_ui_auditor_charter.py`, `tests/test_roster_name_collisions.py`, `tests/test_agent_definitions.py` (diff), `tests/test_apply_theme.py` (diff), `tests/test_sync_theme_mirroring.py` (diff), `README.md` (diff), repo memory notes for this repo in the brain.
