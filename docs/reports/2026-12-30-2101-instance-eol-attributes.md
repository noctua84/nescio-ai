# QA Audit Report: LF line-ending policy carried into synced instances (re-review)

**Date:** 2026-12-30
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-30-2019-instance-eol-attributes.md` (prior Commit ac4d86e). Fix round d82c1de..2693aab on `claude/infallible-carson-04a64e`, plus every prior finding. Base origin/main (0b0f728).
**Commit:** 2693aab252597a2f31385475e683bb7ee4fd78fb
**Tree:** be41ea39ca40bec2b0017b453dca06e22cdc8546
**Verdict:** FAIL
**Severity Summary:** 0 Critical | 1 Major | 0 Minor | 2 Info

## Executive Summary

All six prior findings are resolved or still hold as judged. The README now documents
the one-time refresh. The tests cover all seven directories and pin the seven files as
byte-identical, and a `*.md eol=crlf` mutant in `skills/` is now caught. The binary
rules are repeated in each nested file, so `git check-attr` gives `text: unset` for
binaries again. The fix round introduced one new Major finding. The README refresh
uses a repo-wide `git reset --hard`, but its warning says it only discards uncommitted
changes "in those paths". A user who follows it loses uncommitted work anywhere in the
instance, including `memory/`. I reproduced this. The wording came from my own prior
recommendation, so the error is mine as well as the builder's. A path-scoped command
does the same refresh without the data loss. I verified it, and the fix is two lines in
the README.

## Findings

### [MAJOR] The README refresh runs a repo-wide `git reset --hard`, but its warning says the data loss is limited to the synced paths

**Category:** Bug (documentation, data loss)
**File(s):** `README.md:305-311`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The new bullet tells the user to commit the sync first, then warns that the refresh
"discards uncommitted changes in those paths". The second command is a bare
`git reset --hard`. That resets every tracked file in the repository, not only the
seven synced directories. A user can reasonably read the warning as "my other work
is safe", for example an uncommitted note in `memory/`, an edit to `CLAUDE.md`, or
instance config. That work is destroyed, and Git cannot recover it, because it was
never committed. My prior report recommended this exact command with this exact
wording ("because the refresh discards uncommitted changes in those paths"). The
builder copied the error from my recommendation.

**Evidence:**
- `README.md:305-306` @ 2693aab: `` `malformed marker ... \r` is the usual sign), **commit the sync first** — this `` / `  discards uncommitted changes in those paths — then run once:`
- `README.md:309` @ 2693aab: `  git rm --cached -r -q agents skills commands hooks scripts github-action tests`
- `README.md:310` @ 2693aab: `  git reset --hard`
- Scratch experiment (`mktemp -d`, git for Windows, `core.autocrlf=true`): an instance clone got `agents/.gitattributes` from HEAD and committed it. It then had an uncommitted line appended to `memory/n.md`:
  ```
  i/lf  w/crlf  attr/text=auto eol=lf   agents/a.md      ; status:  M memory/n.md
  --- README procedure (git rm --cached -r -q agents && git reset -q --hard)
  i/lf  w/lf    attr/text=auto eol=lf   agents/a.md      ; status: clean
  tail -1 memory/n.md -> "note"        (uncommitted line gone)
  ```
- The same setup with a path-scoped alternative:
  ```
  --- git rm --cached -r -q agents && git checkout HEAD -- agents
  i/lf  w/lf    attr/text=auto eol=lf   agents/a.md
  status:  M memory/n.md ; tail -1 memory/n.md -> "uncommitted work"   (preserved)
  ```

**Impact:**
Anyone following the documented procedure who has uncommitted work outside the seven
framework directories loses it. The procedure is aimed at exactly the users who
reported the bug, and the warning points them away from the risk. The
workaround is to commit or back up everything first, but the README does not say so.

**Reproduction Steps:**
1. In a Windows instance with CRLF framework files, sync, then commit the sync.
2. Edit any tracked file outside the synced directories (for example `memory/MEMORY.md`) and do not commit it.
3. Run the two README commands. Expected, per the warning: only changes under the synced paths are discarded. Actual: the edit to `memory/MEMORY.md` is gone.

**Recommended Fix:**
Replace `git reset --hard` with a path-scoped checkout. The warning then becomes true:
```bash
git rm --cached -r -q agents skills commands hooks scripts github-action tests
git checkout HEAD -- agents skills commands hooks scripts github-action tests
```
I verified this command in the scratch instance. It turns `w/crlf` into `w/lf`,
leaves the status clean apart from the unrelated edit, and preserves the edit. The
other option is to keep `reset --hard` and change the warning to "this discards
**every** uncommitted change in the repository, so commit or stash everything first".
The path-scoped form is safer. Either is a one-commit `[docs]` fix.

---

### [INFO] The root-file enumeration in the FRAMEWORK_PATHS comment leaves out `CONTRIBUTING.md` and `LICENSE`

**Category:** Maintainability
**File(s):** `scripts/sync_from_upstream.py:240-242`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The comment that resolves the prior Info finding names `conftest.py`, `install.py`,
`pyproject.toml`, `uv.lock` and `*.example`. `FRAMEWORK_PATHS` also syncs
`CONTRIBUTING.md` and `LICENSE`. The `*.example` glob does not literally match
`stores.example.json` or `serena.mcp.example.json`. I checked the claim that nothing
depends on these files' line endings. The repo readers found (`tests/test_install_pr_qa_gate.py:233`,
`tests/test_sync_from_upstream.py:307`, `scripts/assess_repo_readiness.py:132`) use
text-mode reads, which normalise newlines. The claim holds.

**Evidence:**
`scripts/sync_from_upstream.py:240` @ 2693aab: `` # The root-level synced files (`conftest.py`, `install.py`, `pyproject.toml`, ``
`scripts/sync_from_upstream.py:241` @ 2693aab: `` # `uv.lock`, `*.example`) sit outside every nested attribute file, so they may be ``

**Recommended Fix:**
Optional. Write "the root-level synced files (everything in FRAMEWORK_PATHS that is
not a directory)" so the comment cannot drift.

---

### [INFO] Instance LFS rules for types outside the six binary patterns are still overridden in synced directories

**Category:** Maintainability
**File(s):** `agents/.gitattributes:15-20` (and six identical siblings)
**Confidence:** [INFERRED]
**Status:** New (residual of prior Minor 2)

**Description:**
The nested files now restore `-text` for the six patterns that the framework root
marks binary. An instance root rule for any other pattern, for example
`*.jpg filter=lfs ... -text`, still loses its `-text` inside the seven directories.
`filter=lfs` survives, and `eol=lf` never adds CR, so LFS pointers are not damaged.
No such file exists in any synced directory today. This is the accepted residual of
the prior Minor finding, recorded so it is not rediscovered.

**Evidence:**
`agents/.gitattributes` @ 2693aab lists exactly `*.woff2`, `*.ttf`, `*.otf`, `*.png`, `*.ico`, `*.pdf` after `* text=auto eol=lf`.

**Recommended Fix:**
None needed now. If the framework ever ships another binary type in a synced
directory, add its line to all seven files. The byte-identity test will enforce the
change in all seven.

---

## Prior Findings Status

| Prior finding | Severity | Status | Evidence |
|---|---|---|---|
| An existing instance stays CRLF after the sync; the refresh is not documented | Major | **Fixed** | `README.md:299` @ 2693aab: `- **Windows instance with CRLF framework files: refresh once.** Each synced`. The procedure works (scratch: `w/crlf` became `w/lf`). Its warning is wrong about scope; see the new Major finding. |
| The checkout test covers only `agents/` and `scripts/` | Minor | **Fixed** | `tests/test_framework_eol_attributes.py:118` @ 2693aab: `        for d in _synced_dirs():`. `:66` adds `test_nested_attribute_files_are_byte_identical`. Mutation on a `git archive HEAD` copy: `*.md eol=crlf` appended to `skills/.gitattributes` gave 2 failures (byte-identity and the `skills/a.md` checkout). The same line appended to all seven files gave 7 failures, so a uniform mutant that the byte-identity test cannot see is still caught by the checkout test. |
| Nested `* text=auto` overrides root `binary` `-text` | Minor | **Fixed** | `agents/.gitattributes` @ 2693aab: `*.png   binary`. `git check-attr -a`: `skills/x/a.png: text: unset`, `scripts/f.woff2: text: unset`, while `agents/a.md: text: auto` and `eol: lf`. The new `test_every_synced_directory_keeps_binary_rules` pins the lines. Residual: see the second Info finding. |
| `CoreMirrorTest` fails in a Windows instance (out of scope) | Info | Unchanged (correctly out of scope) | No change was expected. |
| Root-level synced files still check out CRLF | Info | **Fixed** | `scripts/sync_from_upstream.py:240-242` @ 2693aab adds the comment. A nit on its enumeration is in the first Info finding. |
| No breakage from the dotfiles in linked directories | Info | Still holds | The fix round only appended lines to the dotfiles. Enumerators still filter by extension or by directory. |

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Nested `.gitattributes` in each synced dir | `* text=auto eol=lf` in all seven | Met | `git rev-parse HEAD:<d>/.gitattributes` gives blob 38007a7 for all seven |
| Root `.gitattributes` stays instance-owned | not in `FRAMEWORK_PATHS` | Met | `test_root_gitattributes_stays_instance_owned` |
| Tests pin the set and the checkout behaviour, with a control | all synced dirs | Met | `tests/test_framework_eol_attributes.py:118-144`; mutation runs above |
| Document the refresh for existing instance checkouts | user-facing note | Partial | Present and functional, but the data-loss warning is wrong about scope (Major) |
| Binary rules preserved inside synced dirs | prior Minor 2 | Met | check-attr above |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Targeted tests | Pass | `pytest tests/test_framework_eol_attributes.py tests/test_sync_from_upstream*.py`: 37 passed |
| Ruff | Pass | `ruff check .`: "All checks passed!", exit 0 |
| Framework's own checkout | Pass | Root and nested rules are the same set (policy plus six binary lines), so behaviour in this repo is unchanged |
| Full suite | Not re-run | I accepted the builder's report (3566 passed, 1 skipped). Only a test file, dotfiles, a comment and the README changed. |
| README refresh procedure | Fail | Repo-wide data loss despite the path-scoped warning (Major) |
| Commit messages | Pass | No bare `#N` or `Refs #N` in d82c1de or 2693aab. No private repo names. |
| README error-string claim | Pass | `scripts/render_tiers.py:91`: `raise TemplateError(f"line {number}: malformed marker {line!r}")` matches the `malformed marker ... \r` hint |

## Recommendations

1. (Major) In `README.md:310`, replace `git reset --hard` with `git checkout HEAD -- agents skills commands hooks scripts github-action tests`. Keep the warning as it is, because it is then accurate.
2. (Info, optional) Make the FRAMEWORK_PATHS root-file comment generic, or list `CONTRIBUTING.md` and `LICENSE`.

## Files Reviewed

- README.md (sync section, lines 280-320)
- agents/, skills/, commands/, hooks/, scripts/, github-action/, tests/ `.gitattributes` (blob identity), root `.gitattributes`
- scripts/sync_from_upstream.py (FRAMEWORK_PATHS comment, lines 225-262)
- tests/test_framework_eol_attributes.py (full)
- scripts/render_tiers.py:91 (error-string claim)
- Readers of root-level synced files: tests/test_install_pr_qa_gate.py, tests/test_sync_from_upstream.py, scripts/assess_repo_readiness.py
- Repo memory `~/.claude/memory/repo/nescio-ai/`: no notes on CRLF, line endings or attributes
