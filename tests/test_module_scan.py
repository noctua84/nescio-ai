"""Tests for scripts/module_scan.py.

These build real throwaway git repositories and run real `git ls-files`, because
the scanner's whole contract is "what git tracks, minus what is not source" --
mocking git would test the mock. `user.email` / `user.name` / `commit.gpgsign`
are set inside each temp repo so this passes on a clean CI machine and on a
developer box with global commit signing enabled.
"""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import module_scan  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(
            f"`git {' '.join(args)}` failed in {repo} (exit {proc.returncode}):\n"
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout.strip()


def _init_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "commit.gpgsign", "false")
    return repo


def _write(repo: Path, rel: str, lines: int) -> Path:
    """Write `rel` with exactly `lines` physical lines, then track it."""
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n" * lines, encoding="utf-8")
    _git(repo, "add", "--", rel)
    return path


class ModuleScanTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = _init_repo(Path(self._tmp.name))

    def paths_over(self, **kw) -> list[str]:
        result = module_scan.scan(
            self.repo, kw.get("tripwire", 400), kw.get("excludes", ())
        )
        return [entry["path"] for entry in result["over"]]


class TestTripwireBoundary(ModuleScanTestCase):
    def test_only_files_strictly_over_the_tripwire_are_reported(self):
        """400 is not over 400. Off-by-one here would flag every file at the limit."""
        _write(self.repo, "under.py", 399)
        _write(self.repo, "exactly.py", 400)
        _write(self.repo, "over.py", 401)
        self.assertEqual(self.paths_over(), ["over.py"])

    def test_tripwire_override_is_honoured(self):
        _write(self.repo, "small.py", 60)
        _write(self.repo, "medium.py", 120)
        self.assertEqual(self.paths_over(tripwire=100), ["medium.py"])

    def test_over_list_is_sorted_by_size_descending(self):
        _write(self.repo, "big.py", 900)
        _write(self.repo, "bigger.py", 1200)
        _write(self.repo, "biggest.py", 1500)
        self.assertEqual(
            self.paths_over(), ["biggest.py", "bigger.py", "big.py"]
        )


class TestExclusions(ModuleScanTestCase):
    def test_generated_vendored_and_lockfiles_are_omitted(self):
        _write(self.repo, "real.py", 500)
        _write(self.repo, "api_pb2.py", 500)
        _write(self.repo, "bundle.min.js", 500)
        _write(self.repo, "node_modules/dep/index.js", 500)
        _write(self.repo, "migrations/0001_initial.py", 500)
        _write(self.repo, "uv.lock", 500)
        self.assertEqual(self.paths_over(), ["real.py"])

    def test_binary_files_are_skipped_not_counted(self):
        blob = self.repo / "image.bin"
        blob.write_bytes(b"\x00\x01" * 5000)
        _git(self.repo, "add", "--", "image.bin")
        result = module_scan.scan(self.repo, 400, ())
        self.assertEqual(result["over"], [])
        self.assertEqual(result["scanned"], 0)

    def test_untracked_and_ignored_files_are_omitted(self):
        _write(self.repo, "tracked.py", 500)
        (self.repo / "untracked.py").write_text("x\n" * 500, encoding="utf-8")
        (self.repo / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
        _git(self.repo, "add", "--", ".gitignore")
        (self.repo / "ignored.py").write_text("x\n" * 500, encoding="utf-8")
        self.assertEqual(self.paths_over(), ["tracked.py"])

    def test_extra_exclude_globs_are_applied(self):
        _write(self.repo, "keep.py", 500)
        _write(self.repo, "CHANGELOG.md", 500)
        self.assertEqual(
            self.paths_over(excludes=("CHANGELOG.md",)), ["keep.py"]
        )


class TestLineCounting(ModuleScanTestCase):
    def test_a_non_utf8_file_is_counted_not_crashed_on(self):
        """Latin-1 bytes are not valid UTF-8. Counting is done on bytes for this."""
        path = self.repo / "latin.py"
        path.write_bytes(("caf\xe9\n" * 500).encode("latin-1"))
        _git(self.repo, "add", "--", "latin.py")
        self.assertEqual(self.paths_over(), ["latin.py"])

    def test_a_final_line_without_a_newline_still_counts(self):
        path = self.repo / "noeol.py"
        path.write_text("x\n" * 400 + "last", encoding="utf-8")
        _git(self.repo, "add", "--", "noeol.py")
        self.assertEqual(module_scan.count_lines(path), 401)

    def test_an_empty_file_counts_zero(self):
        path = self.repo / "empty.py"
        path.write_text("", encoding="utf-8")
        self.assertEqual(module_scan.count_lines(path), 0)

    def test_count_lines_from_bytes_matches_count_lines_on_the_same_content(self):
        """`count_lines` is a thin delegation to `count_lines_from_bytes` --
        pin the two together so a future edit to one cannot silently drift
        from the other (see module_gate.find_hits, the second caller this
        split exists for)."""
        data = ("x\n" * 400 + "last").encode("utf-8")
        path = self.repo / "delegated.py"
        path.write_bytes(data)
        self.assertEqual(
            module_scan.count_lines(path), module_scan.count_lines_from_bytes(data)
        )
        self.assertEqual(module_scan.count_lines_from_bytes(data), 401)

    def test_count_lines_from_bytes_detects_binary_without_touching_disk(self):
        data = b"\x00\x01" * 5000
        self.assertIsNone(module_scan.count_lines_from_bytes(data))

    def test_count_lines_from_bytes_on_empty_bytes_is_zero(self):
        self.assertEqual(module_scan.count_lines_from_bytes(b""), 0)


class TestReportAndExit(ModuleScanTestCase):
    def test_an_empty_repo_reports_cleanly_and_exits_zero(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = module_scan.main(["--repo", str(self.repo)])
        self.assertEqual(rc, 0)

    def test_exit_is_zero_even_when_files_are_over(self):
        """It is a report, not a gate. A non-zero exit would make it a CI blocker."""
        _write(self.repo, "huge.py", 5000)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = module_scan.main(["--repo", str(self.repo)])
        self.assertEqual(rc, 0)

    def test_json_output_shape_is_stable(self):
        _write(self.repo, "huge.py", 1200)
        result = module_scan.scan(self.repo, 400, ())
        payload = json.loads(json.dumps(result))
        self.assertEqual(payload["tripwire"], 400)
        self.assertEqual(payload["scanned"], 1)
        self.assertEqual(
            payload["over"], [{"path": "huge.py", "lines": 1200, "tripwire": 400}]
        )

    def test_cli_without_a_tripwire_flag_uses_the_built_in_default(self):
        """The scan helpers above pass an explicit 400; this is the one path
        that proves `main` falls back to `DEFAULT_TRIPWIRE` itself."""
        default = module_scan.DEFAULT_TRIPWIRE
        _write(self.repo, "at.py", default)
        _write(self.repo, "over.py", default + 1)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = module_scan.main(["--repo", str(self.repo), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["tripwire"], default)
        self.assertEqual(
            payload["over"],
            [{"path": "over.py", "lines": default + 1, "tripwire": default}],
        )

    def test_scanned_counts_every_eligible_file_not_just_the_over_ones(self):
        _write(self.repo, "small.py", 10)
        _write(self.repo, "huge.py", 1200)
        result = module_scan.scan(self.repo, 400, ())
        self.assertEqual(result["scanned"], 2)
        self.assertEqual(len(result["over"]), 1)


class TestFormatReport(ModuleScanTestCase):
    def test_clean_report_names_no_files_over(self):
        _write(self.repo, "small.py", 10)
        result = module_scan.scan(self.repo, 400, ())
        report = module_scan.format_report(result, None)
        self.assertIn("no files over tripwire (>400 lines)", report)
        self.assertIn("1 files scanned", report)

    def test_top_truncates_rows_but_not_the_total(self):
        _write(self.repo, "a.py", 1000)
        _write(self.repo, "b.py", 900)
        _write(self.repo, "c.py", 800)
        result = module_scan.scan(self.repo, 400, ())
        report = module_scan.format_report(result, 2)
        self.assertIn("a.py", report)
        self.assertIn("b.py", report)
        self.assertNotIn("c.py", report)
        self.assertIn("3 files over, 3 scanned", report)

    def test_top_zero_does_not_falsely_report_clean_when_files_are_over(self):
        """Regression: `--top 0` truncates the displayed rows to nothing, but the
        report must still say files are over -- not fall into the "clean" branch,
        which is keyed on the full `over` list, not the truncated display."""
        _write(self.repo, "huge.py", 5000)
        result = module_scan.scan(self.repo, 400, ())
        report = module_scan.format_report(result, 0)
        self.assertNotIn("no files over tripwire", report)
        self.assertIn("1 files over, 1 scanned", report)
        self.assertNotIn("huge.py", report)


class TestTestTripwire(ModuleScanTestCase):
    """Test files are measured against the test tripwire (default 800)."""

    def test_test_file_under_800_is_not_reported(self):
        _write(self.repo, "tests/test_x.py", 600)
        self.assertEqual(self.paths_over(), [])

    def test_test_file_over_800_is_reported_with_its_tripwire(self):
        _write(self.repo, "tests/test_x.py", 900)
        _write(self.repo, "src/app.py", 500)
        _write(self.repo, "src/small_test.py", 700)
        result = module_scan.scan(self.repo, 400, ())
        self.assertEqual(result["test_tripwire"], 800)
        self.assertEqual(
            result["over"],
            [
                {"path": "tests/test_x.py", "lines": 900, "tripwire": 800},
                {"path": "src/app.py", "lines": 500, "tripwire": 400},
            ],
        )

    def test_test_tripwire_boundary_is_strict(self):
        _write(self.repo, "tests/test_at.py", 800)
        _write(self.repo, "tests/test_over.py", 801)
        self.assertEqual(self.paths_over(), ["tests/test_over.py"])

    def test_scan_honours_an_explicit_test_tripwire(self):
        _write(self.repo, "tests/test_x.py", 900)
        result = module_scan.scan(self.repo, 400, (), test_tripwire=1000)
        self.assertEqual(result["over"], [])
        self.assertEqual(result["test_tripwire"], 1000)

    def _main_json(self, *extra: str) -> dict:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = module_scan.main(["--repo", str(self.repo), "--json", *extra])
        self.assertEqual(rc, 0)
        return json.loads(buf.getvalue())

    def test_cli_default_and_test_tripwire_flag(self):
        _write(self.repo, "tests/test_x.py", 900)
        default = self._main_json()
        self.assertEqual(default["test_tripwire"], 800)
        self.assertEqual([e["path"] for e in default["over"]], ["tests/test_x.py"])

        raised = self._main_json("--test-tripwire", "1000")
        self.assertEqual(raised["test_tripwire"], 1000)
        self.assertEqual(raised["over"], [])

        lowered = self._main_json("--test-tripwire", "500")
        self.assertEqual(
            lowered["over"], [{"path": "tests/test_x.py", "lines": 900, "tripwire": 500}]
        )

    def test_negative_test_tripwire_is_rejected(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as cm:
                module_scan.main(["--repo", "unused", "--test-tripwire", "-1"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--test-tripwire", buf.getvalue())


class TestArgumentValidation(unittest.TestCase):
    """Validation happens before the repo is ever touched, so these do not need
    the real-git-repo fixture from ModuleScanTestCase -- an arbitrary --repo
    value is enough."""

    def test_top_zero_is_rejected(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as cm:
                module_scan.main(["--repo", "unused", "--top", "0"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--top", buf.getvalue())
        self.assertIn("at least 1", buf.getvalue())

    def test_top_negative_is_rejected(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as cm:
                module_scan.main(["--repo", "unused", "--top", "-1"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--top", buf.getvalue())
        self.assertIn("at least 1", buf.getvalue())

    def test_negative_tripwire_is_rejected(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as cm:
                module_scan.main(["--repo", "unused", "--tripwire", "-1"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--tripwire", buf.getvalue())
        self.assertIn("must not be negative", buf.getvalue())


class TestMissingGit(unittest.TestCase):
    """tracked_files must survive missing git executable."""

    def test_tracked_files_returns_empty_list_when_git_is_unavailable(self):
        """When git is not on PATH, tracked_files returns [] rather than raising."""
        repo = Path("/nonexistent")
        with mock.patch("module_scan.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("git not found")
            result = module_scan.tracked_files(repo)
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
