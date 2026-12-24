"""Tests for scripts/record_qa_verdict.py — the reviewer's verdict recorder.

Every test runs the script as a subprocess with cwd in a temp repo that pushes
to a bare ``origin``, so ``origin/main`` resolves exactly as in a real clone.
Exit codes: 0 recorded, 1 one-line ``FAIL: <reason>``, 2 usage / not a repo.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hooks import qa_verdict_store as store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "record_qa_verdict.py"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _commit_file(repo: Path, rel: str, body: str, msg: str) -> str:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    _git(repo, "add", "--", rel)
    _git(repo, "commit", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _finding(sev: str, conf: str, status: str = "New", title: str = "Finding") -> str:
    return (f"### [{sev.upper()}] {title}\n\n**Category:** Bug\n"
            f"**File(s):** `src/a.py:1`\n**Confidence:** [{conf.upper()}]\n"
            f"**Status:** {status}\n\n**Description:**\ntext\n\n")


class RecorderTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(self.root),
                    "PYTHONIOENCODING": "utf-8", "GIT_TERMINAL_PROMPT": "0"}
        self.origin = self.root / "origin.git"
        self.origin.mkdir()
        _git(self.origin, "init", "--bare", "-b", "main")
        self.repo = self.root / "work"
        self.repo.mkdir()
        _git(self.repo, "init", "-b", "main")
        _git(self.repo, "config", "user.email", "test@example.invalid")
        _git(self.repo, "config", "user.name", "Test")
        _git(self.repo, "config", "commit.gpgsign", "false")
        _commit_file(self.repo, "README.md", "readme\n", "init")
        _git(self.repo, "remote", "add", "origin", str(self.origin))
        _git(self.repo, "push", "-q", "origin", "main")
        _git(self.repo, "fetch", "-q", "origin")
        self.main_sha = _git(self.repo, "rev-parse", "HEAD")
        _git(self.repo, "checkout", "-q", "-b", "feat")
        _commit_file(self.repo, "src/a.py", "print('a')\n", "feat: a")
        self.reports = self.root / "reports"
        self.reports.mkdir()

    # --- helpers ---
    @property
    def head(self) -> str:
        return _git(self.repo, "rev-parse", "HEAD")

    @property
    def tree(self) -> str:
        return _git(self.repo, "rev-parse", "HEAD^{tree}")

    @property
    def store_path(self) -> Path:
        return self.repo / ".git" / "nescio-qa"

    def report(self, verdict: str = "PASS", findings: str = "", *, commit: str | None = None,
               tree: str | None = None, summary: str | None = None,
               name: str = "report.md", where: Path | None = None) -> Path:
        lines = ["# QA Audit Report: feat", "", "**Date:** 2026-12-23",
                 f"**Commit:** {self.head if commit is None else commit}",
                 f"**Tree:** {self.tree if tree is None else tree}",
                 f"**Verdict:** {verdict}"]
        if summary is not None:
            lines.append(f"**Severity Summary:** {summary}")
        lines += ["", "## Findings", "", findings]
        path = (where or self.reports) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def run_rec(self, *args: str, cwd: Path | None = None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.repo,
                              capture_output=True, text=True, encoding="utf-8",
                              env=self.env, stdin=subprocess.DEVNULL, timeout=60)

    def assert_recorded(self, proc, verdict: str) -> dict:
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(f"recorded {verdict} for tree {self.tree} (commit {self.head})",
                      proc.stdout)
        rec = store.read_record(self.store_path, self.tree)
        self.assertIsNotNone(rec, "a valid record must be readable after exit 0")
        self.assertEqual(rec["verdict"], verdict)
        return rec

    def assert_fail(self, proc, *needles: str) -> str:
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        fails = [ln for ln in proc.stdout.splitlines() if ln.startswith("FAIL")]
        self.assertEqual(len(fails), 1, f"want exactly one FAIL line:\n{proc.stdout}")
        self.assertTrue(fails[0].startswith("FAIL: "), fails[0])
        for needle in needles:
            self.assertIn(needle.lower(), fails[0].lower())
        self.assertFalse(self.store_path.exists() and any(self.store_path.glob("*.json")),
                         "no record may be written on exit 1")
        return fails[0]


class RecordSuccessTest(RecorderTestBase):
    def test_clean_pass_is_recorded_with_full_record(self):
        report = self.report("PASS", _finding("info", "verified"))
        proc = self.run_rec("--report", str(report))
        rec = self.assert_recorded(proc, "PASS")
        self.assertEqual(rec["schema"], 1)
        self.assertEqual(rec["sha"], self.head)
        self.assertEqual(rec["tree"], self.tree)
        self.assertTrue(Path(rec["report_path"]).is_absolute())
        self.assertEqual(Path(rec["report_path"]).resolve(), report.resolve())
        self.assertEqual(rec["counts"]["info"]["verified"], 1)
        self.assertEqual(rec["unverified_blockers"], 0)
        self.assertIsNone(store.verify_integrity(rec))

    def test_prints_findings_table(self):
        report = self.report("PASS_WITH_FINDINGS",
                             _finding("minor", "inferred", "Open", "Tidy names"))
        proc = self.run_rec("--report", str(report))
        self.assert_recorded(proc, "PASS_WITH_FINDINGS")
        row = next(ln for ln in proc.stdout.splitlines() if "Tidy names" in ln)
        for cell in ("minor", "inferred", "Open"):
            self.assertIn(cell, row)

    def test_relative_report_path_recorded_absolute(self):
        self.report("PASS", where=self.repo / "docs" / "reports")
        proc = self.run_rec("--report", "docs/reports/report.md")
        rec = self.assert_recorded(proc, "PASS")
        self.assertEqual(Path(rec["report_path"]).resolve(),
                         (self.repo / "docs" / "reports" / "report.md").resolve())

    def test_fail_verdict_is_recorded(self):
        # A correct FAIL report is still a verdict; the gate decides what it means.
        report = self.report("FAIL", _finding("critical", "verified"))
        self.assert_recorded(self.run_rec("--report", str(report)), "FAIL")

    def test_fixed_findings_are_ignored(self):
        report = self.report("PASS", _finding("critical", "verified", "Fixed (in abc123)"))
        rec = self.assert_recorded(self.run_rec("--report", str(report)), "PASS")
        self.assertEqual(rec["counts"]["critical"]["verified"], 0)

    def test_unverified_blocker_banner(self):
        report = self.report("PASS_WITH_FINDINGS",
                             _finding("critical", "unverified", title="Maybe")
                             + _finding("major", "unverified", title="Perhaps"))
        proc = self.run_rec("--report", str(report))
        rec = self.assert_recorded(proc, "PASS_WITH_FINDINGS")
        self.assertEqual(rec["unverified_blockers"], 2)
        self.assertIn("WARNING: 2 Critical/Major finding(s) are UNVERIFIED — verdict is "
                      "PASS_WITH_FINDINGS; resolve or confirm with the user.", proc.stdout)

    def test_no_banner_without_unverified_blockers(self):
        report = self.report("PASS_WITH_FINDINGS", _finding("minor", "unverified"))
        proc = self.run_rec("--report", str(report))
        self.assert_recorded(proc, "PASS_WITH_FINDINGS")
        self.assertNotIn("WARNING", proc.stdout)

    def test_severity_summary_mismatch_only_warns(self):
        report = self.report("PASS_WITH_FINDINGS", _finding("minor", "verified"),
                             summary="0 Critical | 2 Major | 0 Minor | 0 Info")
        proc = self.run_rec("--report", str(report))
        self.assert_recorded(proc, "PASS_WITH_FINDINGS")
        warn = [ln for ln in proc.stdout.splitlines() if ln.startswith("WARNING")]
        self.assertEqual(len(warn), 1, proc.stdout)
        self.assertIn("Severity Summary", warn[0])

    def test_matching_severity_summary_is_silent(self):
        report = self.report("PASS_WITH_FINDINGS",
                             _finding("minor", "verified")
                             + _finding("major", "verified", "Fixed"),
                             summary="0 Critical | 0 Major | 1 Minor | 0 Info")
        proc = self.run_rec("--report", str(report))
        self.assert_recorded(proc, "PASS_WITH_FINDINGS")
        self.assertNotIn("WARNING", proc.stdout)

    def test_idempotent_rerun(self):
        report = self.report("PASS_WITH_FINDINGS", _finding("minor", "verified"))
        first = self.assert_recorded(self.run_rec("--report", str(report)),
                                     "PASS_WITH_FINDINGS")
        second = self.assert_recorded(self.run_rec("--report", str(report)),
                                      "PASS_WITH_FINDINGS")
        first.pop("ts")
        second.pop("ts")
        self.assertEqual(first, second)
        self.assertEqual([p.name for p in self.store_path.iterdir()], [f"{self.tree}.json"])

    def test_record_lands_in_common_dir_from_linked_worktree(self):
        wt = self.root / "wt"
        _git(self.repo, "worktree", "add", "-q", "-b", "wt-branch", str(wt))
        report = self.report("PASS")  # same tree and commit as the main checkout
        proc = self.run_rec("--report", str(report), cwd=wt)
        self.assert_recorded(proc, "PASS")
        self.assertFalse((wt / "nescio-qa").exists())


class DirtyTreeTest(RecorderTestBase):
    def test_unrelated_dirty_noise_is_allowed(self):
        (self.repo / ".idea").mkdir()
        (self.repo / ".idea" / "workspace.xml").write_text("<x/>", encoding="utf-8")
        (self.repo / "README.md").write_text("edited, but not part of the change\n",
                                             encoding="utf-8")
        (self.repo / "scratch.txt").write_text("x", encoding="utf-8")
        report = self.report("PASS")
        self.assert_recorded(self.run_rec("--report", str(report)), "PASS")

    def test_exempt_dirty_paths_are_allowed(self):
        _commit_file(self.repo, "docs/guide.md", "g\n", "docs")
        _commit_file(self.repo, "memory/m.json", "{}\n", "mem")
        (self.repo / "docs" / "guide.md").write_text("edited\n", encoding="utf-8")
        (self.repo / "memory" / "m.json").write_text("[]\n", encoding="utf-8")
        report = self.report("PASS", where=self.repo / "docs" / "reports")
        self.assert_recorded(self.run_rec("--report", str(report)), "PASS")

    def test_modified_file_in_the_change_fails(self):
        (self.repo / "src" / "a.py").write_text("print('changed')\n", encoding="utf-8")
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report)), "dirty", "src/a.py")

    def test_staged_file_in_the_change_fails(self):
        (self.repo / "src" / "a.py").write_text("print('staged')\n", encoding="utf-8")
        _git(self.repo, "add", "src/a.py")
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report)), "dirty", "src/a.py")

    def test_deleted_file_in_the_change_fails(self):
        (self.repo / "src" / "a.py").unlink()
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report)), "dirty", "src/a.py")

    def test_no_base_resolves_any_non_exempt_dirty_path_fails(self):
        _git(self.repo, "remote", "remove", "origin")
        (self.repo / "scratch.txt").write_text("x", encoding="utf-8")
        report = self.report("PASS")
        line = self.assert_fail(self.run_rec("--report", str(report)), "dirty",
                                "scratch.txt")
        self.assertIn("base", line.lower())

    def test_no_base_resolves_exempt_only_dirt_is_allowed(self):
        _git(self.repo, "remote", "remove", "origin")
        report = self.report("PASS", where=self.repo / "docs" / "reports")
        self.assert_recorded(self.run_rec("--report", str(report)), "PASS")


class BaseResolutionTest(RecorderTestBase):
    """Proved through the dirty check: the base decides which paths are "the change"."""

    def setUp(self):
        super().setUp()
        # origin/stack sits on main, so src/a.py is in the change; local stack sits
        # on HEAD, so against it nothing has changed.
        _git(self.repo, "push", "-q", "origin", f"{self.main_sha}:refs/heads/stack")
        _git(self.repo, "fetch", "-q", "origin")
        _git(self.repo, "branch", "stack", "HEAD")
        (self.repo / "src" / "a.py").write_text("print('dirty')\n", encoding="utf-8")

    def test_origin_ref_preferred_over_local(self):
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report), "--base", "stack"),
                         "dirty", "src/a.py")

    def test_local_ref_used_when_no_origin_ref(self):
        _git(self.repo, "branch", "local-only", "HEAD")
        report = self.report("PASS")
        self.assert_recorded(self.run_rec("--report", str(report), "--base", "local-only"),
                             "PASS")

    def test_default_base_is_origin_default_branch(self):
        # No --base: origin/main is the base, so the dirty src/a.py overlaps.
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report)), "dirty", "src/a.py")

    def test_unknown_base_is_a_usage_error_not_a_fallback(self):
        report = self.report("PASS")
        proc = self.run_rec("--report", str(report), "--base", "no-such")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("--base 'no-such'", proc.stderr)
        self.assertFalse(self.store_path.exists() and any(self.store_path.glob("*.json")))

    def test_remote_qualified_base_resolves(self):
        # origin/stack sits on main: src/a.py is in the change, so the dirty file overlaps.
        report = self.report("PASS")
        self.assert_fail(self.run_rec("--report", str(report), "--base", "origin/stack"),
                         "dirty", "src/a.py")

    def test_full_ref_and_sha_base_resolve(self):
        report = self.report("PASS")
        for base in ("refs/heads/stack", self.head):  # both sit on HEAD: no overlap
            with self.subTest(base=base):
                self.assert_recorded(self.run_rec("--report", str(report), "--base", base),
                                     "PASS")


class FailExitTest(RecorderTestBase):
    def test_unreadable_report(self):
        missing = self.reports / "nope.md"
        self.assert_fail(self.run_rec("--report", str(missing)), "report")

    def test_report_is_a_directory(self):
        self.assert_fail(self.run_rec("--report", str(self.reports)), "report")

    def test_missing_confidence_is_not_parseable(self):
        report = self.report("FAIL", "### [MAJOR] Untagged\n\n**Status:** New\n")
        self.assert_fail(self.run_rec("--report", str(report)), "Untagged")

    def test_commit_not_head(self):
        report = self.report("PASS", commit=self.main_sha)
        self.assert_fail(self.run_rec("--report", str(report)), "commit", self.head)

    def test_missing_commit(self):
        path = self.reports / "r.md"
        path.write_text(f"**Tree:** {self.tree}\n**Verdict:** PASS\n", encoding="utf-8")
        self.assert_fail(self.run_rec("--report", str(path)), "commit")

    def test_short_commit_sha_is_not_head(self):
        report = self.report("PASS", commit=self.head[:12])
        self.assert_fail(self.run_rec("--report", str(report)), "commit")

    def test_tree_not_head_tree(self):
        main_tree = _git(self.repo, "rev-parse", f"{self.main_sha}^{{tree}}")
        report = self.report("PASS", tree=main_tree)
        self.assert_fail(self.run_rec("--report", str(report)), "tree", self.tree)

    def test_tree_given_as_commit_sha(self):
        report = self.report("PASS", tree=self.head)
        self.assert_fail(self.run_rec("--report", str(report)), "tree")

    def test_none_verdict(self):
        report = self.report("NONE — target is not HEAD")
        self.assert_fail(self.run_rec("--report", str(report)), "verdict", "NONE")

    def test_unknown_verdict(self):
        for verdict in ("APPROVED", ""):
            with self.subTest(verdict=verdict):
                report = self.report(verdict)
                self.assert_fail(self.run_rec("--report", str(report)), "verdict")

    def test_verdict_differs_from_derived(self):
        cases = (("PASS", _finding("major", "inferred"), "FAIL"),
                 ("PASS", _finding("minor", "verified"), "PASS_WITH_FINDINGS"),
                 ("FAIL", _finding("critical", "unverified"), "PASS_WITH_FINDINGS"),
                 ("PASS_WITH_FINDINGS", "", "PASS"))
        for stated, findings, derived in cases:
            with self.subTest(stated=stated, derived=derived):
                report = self.report(stated, findings)
                line = self.assert_fail(self.run_rec("--report", str(report)), "verdict")
                self.assertIn(f"({derived})", line)

    def test_fenced_critical_does_not_drive_verdict(self):
        fenced = "```markdown\n" + _finding("critical", "verified") + "```\n"
        report = self.report("FAIL", fenced)
        self.assert_fail(self.run_rec("--report", str(report)), "verdict", "(PASS)")


class ErrorExitTest(RecorderTestBase):
    def test_not_a_repo_exits_2(self):
        plain = self.root / "plain"
        plain.mkdir()
        report = self.report("PASS")
        proc = self.run_rec("--report", str(report), cwd=plain)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertNotIn("recorded", proc.stdout)

    def test_repo_without_commits_exits_2(self):
        empty = self.root / "empty"
        empty.mkdir()
        _git(empty, "init", "-b", "main")
        report = self.report("PASS")
        proc = self.run_rec("--report", str(report), cwd=empty)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_missing_report_argument_exits_2(self):
        proc = self.run_rec()
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("--report", proc.stderr)

    def test_unknown_argument_exits_2(self):
        report = self.report("PASS")
        proc = self.run_rec("--report", str(report), "--bogus")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertFalse(self.store_path.exists())

    def test_help_exits_0_and_names_arguments(self):
        proc = self.run_rec("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--report", proc.stdout)
        self.assertIn("--base", proc.stdout)


class RecordFileTest(RecorderTestBase):
    def test_record_is_valid_json_on_disk(self):
        report = self.report("PASS")
        self.assert_recorded(self.run_rec("--report", str(report)), "PASS")
        raw = json.loads(store.record_path(self.store_path, self.tree)
                         .read_text(encoding="utf-8"))
        self.assertEqual(set(raw), {"schema", "sha", "tree", "verdict", "report_path",
                                    "counts", "unverified_blockers", "ts"})
        self.assertEqual(set(raw["counts"]), set(store.SEVERITIES))

    def test_new_commit_needs_a_new_record(self):
        report = self.report("PASS")
        self.assert_recorded(self.run_rec("--report", str(report)), "PASS")
        old_tree = self.tree
        _commit_file(self.repo, "src/b.py", "b\n", "feat: b")
        # The old report now names a stale commit and tree.
        self.assert_fail_without_store_check(self.run_rec("--report", str(report)))
        self.assertIsNone(store.read_record(self.store_path, self.tree))
        self.assertIsNotNone(store.read_record(self.store_path, old_tree))

    def assert_fail_without_store_check(self, proc):
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(len([ln for ln in proc.stdout.splitlines()
                              if ln.startswith("FAIL: ")]), 1)


if __name__ == "__main__":
    unittest.main()
