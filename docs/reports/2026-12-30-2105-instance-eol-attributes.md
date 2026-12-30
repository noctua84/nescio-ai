# QA Audit Report: LF line-ending policy carried into synced instances (re-review 2)

**Date:** 2026-12-30
**Auditor:** Reviewer
**Scope:** Re-review of `docs/reports/2026-12-30-2101-instance-eol-attributes.md` (prior Commit 2693aab). Fix round 2693aab..22507da (a972c0e, 22507da) on `claude/infallible-carson-04a64e`, plus every prior Critical/Major finding. Base origin/main (0b0f728).
**Commit:** 22507daecc50d287af99febb58d164cef95dfd28
**Tree:** a39c2388668c4f1f66fb9f4e3637ffb30544955d
**Verdict:** PASS
**Severity Summary:** 0 Critical | 0 Major | 0 Minor | 0 Info

## Executive Summary

The prior Major is fixed. The README refresh now runs a path-scoped
`git checkout HEAD -- <7 dirs>` instead of a repo-wide `git reset --hard`, and the warning
now describes what the command does. I reproduced it on a real CRLF clone (Git for
Windows, `core.autocrlf=true`). `w/crlf` became `w/lf`. Uncommitted edits to
`memory/n.md` and `CLAUDE.md` survived, and so did an untracked file inside a synced
directory. Only the uncommitted edit inside a synced directory was overwritten, which
the warning says will happen. The Info on the root-file comment is also fixed: it now
names all seven root-level files. Neither commit introduced a regression. The targeted
tests pass (37), ruff is clean, and `git diff --check` is clean. The one accepted
residual (the LFS Info) carries forward unchanged, and I am not counting it as an open
finding.

## Findings

No new findings.

## Prior Findings Status

| Prior finding | Severity | Status | Evidence |
|---|---|---|---|
| The README refresh runs a repo-wide `git reset --hard`, but its warning says the data loss is limited to the synced paths | Major | **Fixed** [VERIFIED] | `README.md:311` @ 22507da: `  git rm --cached -r -q agents skills commands hooks scripts github-action tests`; `README.md:312` @ 22507da: `  git checkout HEAD -- agents skills commands hooks scripts github-action tests`; `README.md:306-307` @ 22507da: `  overwrites uncommitted changes inside those seven directories only (the rest` / `  of your working tree is untouched), so commit the sync and any edits there`. Scratch reproduction (`mktemp -d`; upstream committed LF; instance cloned with `core.autocrlf=true`; nested `.gitattributes` committed; then edits to `memory/n.md`, `CLAUDE.md` and `agents/a.md` left uncommitted, plus an untracked `agents/untracked.md`). Before: `w/crlf scripts/s.py`, `w/mixed agents/a.md`. After the two README commands (rc 0): every file under `agents/` and `scripts/` is `w/lf`; status is ` M CLAUDE.md`, ` M memory/n.md`, `?? agents/untracked.md`; `memory/n.md` still ends `uncommitted`; `CLAUDE.md` still ends `edit`; the `agents/a.md` edit is gone, as the warning says. The controller's 76→0 result is consistent with this. |
| The root-file enumeration in the FRAMEWORK_PATHS comment leaves out `CONTRIBUTING.md` and `LICENSE` | Info | **Fixed** [VERIFIED] | `scripts/sync_from_upstream.py:241` @ 22507da: `` # `uv.lock`, `CONTRIBUTING.md`, `LICENSE`, `*.example`) sit outside every nested ``. Every non-directory entry in `FRAMEWORK_PATHS` (lines 245-264) is now covered by a named file or the `*.example` shorthand. The comment change is comment-only. |
| Instance LFS rules for types outside the six binary patterns are still overridden in synced directories | Info | Open (accepted residual, no change expected) | No change in this round. The fix is still the one recorded in the prior report: if the framework ships a new binary type, add its line to all seven files. |

## Regression Check (fix-round commits)

- **a972c0e (README only, +4/-2).** Only the warning and the second command changed. The
  `git ls-files --eol ... | grep w/crlf` check line is unchanged and still correct. The
  new command does not destroy anything the old one preserved. It touches tracked
  content under the seven directories only.
  - Edge observed in scratch (not a finding): if one of the seven directories is absent
    from an instance, `git rm --cached` fails with `fatal: pathspec ... did not match`
    (rc 128) and changes nothing, and `git checkout` likewise refuses. The procedure
    therefore fails safe, not destructively. All seven are in `FRAMEWORK_PATHS`, so a
    synced instance has them.
  - A file staged but never committed inside a synced directory ends up untracked with
    its content intact. The "commit ... any edits there" instruction already covers
    this.
- **22507da (comment only, +3/-2).** No code change. The `Claude Haiku 5.5` trailer is
  intentional, per the caller.
- **Commit messages.** Neither commit contains a bare `#N` or `Refs`. Neither names a
  private repo.

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Fix prior Major | README refresh limited to the synced directories, with an accurate warning | Met | `README.md:306-312` @ 22507da; scratch reproduction above |
| Fix prior Info (comment) | Name `CONTRIBUTING.md` and `LICENSE` | Met | `scripts/sync_from_upstream.py:241` @ 22507da |
| LFS residual Info | No change needed | Met | Unchanged, as intended |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Targeted tests | Pass | `pytest -q tests/test_framework_eol_attributes.py tests/test_sync_from_upstream*.py`: 37 passed |
| Ruff | Pass | `ruff check .`: exit 0 |
| Whitespace | Pass | `git diff --check origin/main..HEAD`: exit 0 |
| README refresh procedure | Pass | CRLF→LF in the seven directories; work outside them is preserved (scratch) |
| Full suite | Not re-run | The round changed only the README and a comment |
| Commit-message hygiene | Pass | No `#N` or `Refs` in a972c0e or 22507da |

## Recommendations

None blocking. The change is ready to merge from the QA side.

## Files Reviewed

- README.md @ 22507da (lines 290-325)
- scripts/sync_from_upstream.py @ 22507da (lines 230-265)
- `git diff 2693aab..22507da` (both commits), and the commit messages
- The prior report `docs/reports/2026-12-30-2101-instance-eol-attributes.md`
- Repo memory `~/.claude/memory/repo/nescio-ai/`: no notes on CRLF, line endings or attributes (checked in the prior round, and this round changes no area that memory covers)
