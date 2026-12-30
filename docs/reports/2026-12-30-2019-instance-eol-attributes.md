# QA Audit Report: LF line-ending policy carried into synced instances

**Date:** 2026-12-30
**Auditor:** Reviewer
**Scope:** commit ac4d86e (`fix: [impl] carry LF line-ending policy into synced instances`), range origin/main (0b0f728)..HEAD on `claude/infallible-carson-04a64e`
**Commit:** ac4d86e0a800d78468d7d028dc35cf8cf3550ddb
**Tree:** 559350ebd8306b15320bd4af220325ae9aa4fce7
**Verdict:** FAIL
**Severity Summary:** 0 Critical | 1 Major | 2 Minor | 3 Info

## Executive Summary

The mechanism is correct. A nested `* text=auto eol=lf` reaches every file in the
seven synced directories. It beats any instance root rule. One pass of the
instance's existing sync script delivers it, and the themed sync path delivers it
too. No loader or installer path reads the new dotfiles. One goal is still not met:
an **existing** instance, which is the case that motivated the fix, stays CRLF
after it syncs and commits the new files. `git status` is clean, and both
`git checkout -- .` and `git add --renormalize .` do nothing, so the 33 failures
remain until the user runs a manual refresh. No document tells them to. The
discovery brief required that note ("document it"). The tests also have one gap:
the checkout test covers only two of the seven directories.

## Findings

### [MAJOR] An existing instance stays CRLF after the sync, and the refresh step is not documented

**Category:** Regression (plan conformance: a required deliverable is missing)
**File(s):** `README.md:297`, `scripts/sync_from_upstream.py:233-239`, `scripts/sync_from_upstream.py:359`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
The sync delivers `<dir>/.gitattributes`, but Git does not rewrite working-tree
files that are already checked out when attributes change. The sync itself does
not rewrite them either: `_files_equal` treats a CRLF copy and an LF copy as
equal, so `plan_sync` never selects a file whose only difference is its line
endings. On an existing Windows instance, every unchanged framework file stays
CRLF after the first sync. The renderer, hook and shebang failures that motivated
the fix therefore continue. Nothing signals this: `git status` is clean, and the
two commands a user would try first have no effect. The README sync section and
the new code comment do not describe a refresh step. The discovery brief listed
this as a constraint: "Existing instance checkouts keep CRLF working copies until
re-checked-out/renormalised; document it." The controller's simulation used a
fresh clone, which is why it did not show the problem.

**Evidence:**
- `scripts/sync_from_upstream.py:359` @ HEAD: `                elif not _files_equal(up / rel, target):`. Only a file that is unequal under newline normalisation is updated.
- `scripts/sync_from_upstream.py:279` @ HEAD: `    return text.replace("\r\n", "\n").replace("\r", "\n")`.
- `README.md:297` @ HEAD: `  Review the diff, then commit it in your instance like any other change.`. This is the whole post-apply guidance. No section mentions line endings or a refresh.
- Experiment with git 2.52.0.windows.1 in a `mktemp -d` scratch area. An instance was cloned with `core.autocrlf=true` and no root attribute. `agents/.gitattributes` and `scripts/.gitattributes` were then copied in from HEAD and committed:
  ```
  i/lf    w/crlf  attr/text=auto eol=lf   agents/a.md        <- after sync + commit
  --- git checkout -- .            -> still w/crlf
  --- git add --renormalize .      -> still w/crlf, status clean
  --- git rm --cached -r -q . && git reset -q --hard
  i/lf    w/lf    attr/text=auto eol=lf   agents/a.md
  ```
- The brain's memory records the same rule for another repo: ".gitattributes does not rewrite files already on disk, so an existing stale checkout is refreshed with `git rm --cached -r . -q && git reset --hard`" (repo memory note `gitattributes-lf-enforcement.md`).

**Impact:**
The user who reported the bug syncs, commits, and still has 33 failing tests, with
no hint about why. They will reasonably conclude the fix does not work. Files that
the same sync updated do become LF, because upstream bytes are copied verbatim.
The instance is then left with a mix of LF and CRLF files, which is harder to
diagnose than the original state.

**Reproduction Steps:**
1. On Windows with `core.autocrlf=true`, take an instance that has no root `.gitattributes` and has CRLF working copies (`git ls-files --eol agents` shows `w/crlf`).
2. Run `python scripts/sync_from_upstream.py --upstream <nescio-ai at ac4d86e> --apply`, then commit.
3. Run `git ls-files --eol agents/_src/tiers.md.tmpl`. Expected: `w/lf`. Actual: `w/crlf`. `python scripts/render_tiers.py` still fails.

**Recommended Fix:**
Add a bullet to README "Keeping your instance in sync". It should say that the
first sync carrying the nested `.gitattributes` needs a one-time refresh, run
after committing, because the refresh discards uncommitted changes in those paths:
`git rm --cached -r -q agents skills commands hooks scripts github-action tests && git reset --hard`.
It should then say how to verify: `git ls-files --eol agents | grep w/crlf` should
print nothing. Two optional additions: mention the step in the
`FRAMEWORK_PATHS` comment, and have `_report` print the hint after `--apply` when
any synced text file still contains `\r\n`. A `[docs]` commit that adds the
README bullet resolves this finding.

---

### [MINOR] The checkout test exercises only `agents/` and `scripts/`; overriding rules in the other five directories go undetected

**Category:** Maintainability (test quality)
**File(s):** `tests/test_framework_eol_attributes.py:47`, `tests/test_framework_eol_attributes.py:90-92`
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
`test_every_synced_directory_pins_lf` checks only that the policy line appears
among the file's active lines. It does not check the attribute that results, so a
later line in the same file can silently override it. The real-git test copies
only the `agents` and `scripts` attribute files. A regression in `skills/`,
`commands/`, `hooks/`, `github-action/` or `tests/` therefore passes every test.

**Evidence:**
- `tests/test_framework_eol_attributes.py:47` @ HEAD: `                self.assertIn(POLICY, _active_lines(attr))`
- `tests/test_framework_eol_attributes.py:91` @ HEAD: `            for d in ("agents", "scripts"):`
- Mutation runs on a `git archive HEAD` copy in a scratch directory:
  - `agents/.gitattributes` changed to `* text=auto`: 2 tests failed (correct).
  - `*.sh eol=crlf` appended to `scripts/.gitattributes`: 1 test failed (correct).
  - `_iter_files` changed to skip dotfiles: 7 subtests failed (correct).
  - `*.md eol=crlf` appended to `skills/.gitattributes`: **6 passed, 0 failed (mutant survives)**.
- The control case is sound. It asserts that `\r\n` is present without the attribute, and it fails loudly (not vacuously) if the host environment stops reproducing the bug.

**Impact:**
A future edit to five of the seven files can bring CRLF back to instances, and CI
would stay green.

**Reproduction Steps:**
1. Append `*.md eol=crlf` to `skills/.gitattributes`.
2. Run `pytest tests/test_framework_eol_attributes.py`. Expected: a failure. Actual: 6 passed.

**Recommended Fix:**
Loop `CheckoutBehaviourTest` over `_synced_dirs()`, writing one `.md` and one
`.sh` file into each directory. Alternatively, assert that all seven files are
byte-identical to one canonical copy, which also pins them against drift (today
they share blob 7ed26c5).

---

### [MINOR] The nested `* text=auto` overrides the `-text` half of root `binary` rules and instance LFS rules inside synced directories

**Category:** Maintainability
**File(s):** `agents/.gitattributes:10` (and the six identical siblings), `.gitattributes:15-20`
**Confidence:** [VERIFIED] for the override; [INFERRED] for the impact
**Status:** New

**Description:**
Git resolves attributes per attribute, and the deeper file wins. Inside the seven
directories, the nested `* text=auto` replaces the `-text` that the root
`*.png binary` sets (and `*.woff2`/`*.ttf`/`*.otf`/`*.ico`/`*.pdf`), and the
`-text` that an instance's `git lfs track` writes. `-diff`, `-merge` and
`filter=lfs` survive. Binary files then depend on Git's auto-detection instead of
the explicit rule. The root file's own comment calls that rule load-bearing.

**Evidence:**
- `.gitattributes` @ HEAD: `# Never touch these — Git's binary detection is good but explicit is safer for` and `*.png   binary`.
- `git check-attr` at HEAD: `brand/x.png: text: unset`, but `skills/x/a.png: text: auto` and `scripts/foo.woff2: text: auto`.
- Scratch instance with root `*.png filter=lfs diff=lfs merge=lfs -text`: `docs/z.png: text: unset`, but `scripts/x.png: text: auto`, `filter: lfs`.
- Today, `git ls-files` finds no png/ttf/woff2/ico/pdf/zip under any synced directory, and all 290 files there are `i/lf w/lf`. There is no current impact.

**Impact:**
The impact is latent. If a skill later ships a binary asset (a font or a PDF),
only auto-detection protects it. `eol=lf` never adds CR on checkout, so LFS
pointers and NUL-bearing binaries are handled correctly. The real risk is a binary
with no NUL in its first 8000 bytes.

**Recommended Fix:**
Repeat the binary lines in each nested file, after the `*` line. Otherwise, add a
comment stating that binary assets in synced directories must be marked in the
nested file, because the root's `binary` rules no longer reach them.

---

### [INFO] `docs_site/.../CoreMirrorTest` fails in a Windows instance after the fix; it is outside the sync's reach

**Category:** Regression
**File(s):** `docs_site/test_workflow_claude_review.py:251-254`
**Confidence:** [VERIFIED] for the byte comparison; [INFERRED] for the instance state
**Status:** New

**Description:**
`test_mirror_is_byte_identical_to_the_shipped_core` compares
`.github/workflows/claude-review-core.yml` (instance-owned, still CRLF) with
`github-action/claude-review-core.yml` (now LF). Before the fix, both files were
CRLF in the instance, so this test went from passing to failing. Neither
`docs_site/` nor `.github/` is in `FRAMEWORK_PATHS`. An instance's copy of
`docs_site/` is frozen at the moment the instance was created, and its `.github/`
is instance-owned by documented design. The framework cannot fix either file
through the sync. The failure is local-only: CI runs on Linux, where checkouts are
LF.
**Judgement: correctly out of scope for this change.** The instance-side fix is
the instance's own root rule (`* text=auto eol=lf`), followed by the refresh from
the Major finding. Separately, the test is stricter than the tool it guards:
`scripts/build_review_core.py:162` @ HEAD compares
`current = _lf(target.read_bytes().decode("utf-8"))`, normalising newlines, while
the test compares raw bytes.

**Evidence:**
`docs_site/test_workflow_claude_review.py:253` @ HEAD: `            _LOCAL_CORE.read_bytes(),`

**Recommended Fix:**
No change is needed in this commit. Optionally, the README note from the Major
finding can tell instance owners that a root `* text=auto eol=lf` covers the
paths they own.

---

### [INFO] Root-level synced files still check out CRLF in an instance

**Category:** Bug (latent)
**File(s):** `scripts/sync_from_upstream.py:253-261`
**Confidence:** [INFERRED]
**Status:** New

**Description:**
`conftest.py`, `install.py`, `pyproject.toml`, `uv.lock`, `CONTRIBUTING.md`,
`LICENSE` and the `*.example` files sit at the root, so no nested file covers
them. The commit message's claim ("every synced directory") is accurate, but the
code comment could also say that root files are not covered. The controller's
simulation found no test that depends on them, and Python, uv and TOML parsers
tolerate CRLF.

**Recommended Fix:**
Add one sentence to the `FRAMEWORK_PATHS` comment stating that root-level synced
files stay under the instance's root policy.

---

### [INFO] No breakage found from the dotfiles in linked directories

**Category:** Regression
**Confidence:** [VERIFIED]
**Status:** New

**Description:**
At BASE, no linked directory had a top-level file outside its usual pattern:
`agents/` and `commands/` held only `*.md`, `hooks/` and `scripts/` only `*.py`,
and `skills/` only directories. Every repo enumerator of these directories filters
by extension or by `is_dir()`:
- `docs_site/gen_catalog.py:149` `glob("*.md")`
- `docs_site/gen_catalog.py:178` `if p.is_dir()`
- `docs_site/gen_commands.py:74` `glob("*.md")`
- `scripts/apply_theme.py:364` `agents_dir.glob("*.md")`
- `tests/test_newline_safe_writes_structural.py:35` `rglob("*.py")`

The themed sync materialises `agents/` with `shutil.copytree`
(`scripts/sync_from_upstream.py:1154`), so the themed path also delivers
`agents/.gitattributes`. `_iter_files` has not changed since it was introduced in
7883d25, so an instance's older copy of the sync script delivers the files in one
pass (the "two syncs" caveat does not apply). `install.py` symlinks whole
directories and has no file filter to update. The deletion gate is unaffected,
because the new files are additions. All seven nested files are byte-identical.

## Plan Conformance

| Task | Criterion | Met / Partial / Missing | Evidence |
|------|-----------|-------------------------|----------|
| Nested `.gitattributes` in each synced dir | `* text=auto eol=lf` in agents, skills, commands, hooks, scripts, github-action, tests | Met | 7 identical blobs 7ed26c5; `git ls-files --eol` shows `attr/text=auto eol=lf` |
| Root `.gitattributes` stays instance-owned | not in `FRAMEWORK_PATHS` | Met | `test_root_gitattributes_stays_instance_owned`; `scripts/sync_from_upstream.py:240-260` |
| Comment in sync_from_upstream.py | explains why the policy travels per directory | Met | `scripts/sync_from_upstream.py:233-239` |
| Tests pin the set and the checkout behaviour, with a control | new test file | Partial | The checkout test covers 2 of 7 directories (Minor finding) |
| Document the refresh for existing instance checkouts (brief: "document it") | user-facing note | Missing | Major finding |

## Regression Check Results

| Feature/Contract | Status | Notes |
|-------------------|--------|-------|
| Framework's own checkout EOL | Pass | 290 files in synced dirs are `i/lf w/lf`. The nested rule is identical to the root rule. |
| `_files_equal` / phantom-update suppression | Pass | Unchanged. The new files appear only as additions. |
| Deletion gate / `partition_deletions` | Pass | No new deletions are introduced. |
| Themed sync path | Pass | `copytree` carries `agents/.gitattributes`, and `apply_theme` globs `*.md`. |
| Instance root rule precedence | Pass (by design) | The nested rule wins for `text`/`eol`. See the Minor finding about `binary`/LFS `-text`. |
| Installer / skill and agent loaders | Pass | All enumerators filter by extension or by directory. |
| Fresh instance clone on Windows | Pass | Controller: 33 failures dropped to 1. The remaining failure is out of scope (Info finding). |
| Existing instance after first sync | Fail | It stays CRLF until a manual refresh (Major finding). |
| Full test suite at HEAD (this Windows checkout) | Pass | `python -m pytest`: 3564 passed, 0 failed, 1 skipped |

## Recommendations

1. (Major) Add the one-time refresh note for existing instances to README "Keeping your instance in sync", and optionally have the sync print a post-apply hint.
2. (Minor) Extend `CheckoutBehaviourTest` to all `_synced_dirs()`, or pin all seven files as byte-identical.
3. (Minor) Repeat the binary lines in the nested files, or document that the root `binary` `-text` no longer reaches the synced directories.
4. (Info) Mention in the `FRAMEWORK_PATHS` comment that root-level synced files are not covered.

## Files Reviewed

- agents/.gitattributes, commands/.gitattributes, github-action/.gitattributes, hooks/.gitattributes, scripts/.gitattributes, skills/.gitattributes, tests/.gitattributes
- scripts/sync_from_upstream.py (FRAMEWORK_PATHS, `_iter_files`, `_files_equal`, `plan_sync`, the themed materialisation path)
- tests/test_framework_eol_attributes.py
- .gitattributes (root), README.md (sync section), install.py (LINKS/symlink)
- scripts/apply_theme.py, scripts/_adopt_common.py, scripts/build_review_core.py
- docs_site/test_workflow_claude_review.py, docs_site/gen_catalog.py, docs_site/gen_commands.py
- Repo memory under ~/.claude/memory/repo/nescio-ai/ (no prior EOL notes), plus the brain's LF-enforcement note for another repo
