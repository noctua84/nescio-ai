"""Behaviour tests for the review core's "Resolve diff base" step.

`github-action/scripts/claude-review/resolve-diff-base.sh` is run directly with
bash inside a tiny real git repository built in a temp dir. The contract under
test: the published `diff_base` is the merge base of the PR's base and head (the
fork point when the PR is behind its base, the base tip when it is up to date),
malformed SHAs fail before anything is written, and unrelated histories fall
back to the base tip with a warning instead of failing the job.

Skipped unless `bash` and `jq` are on PATH (the shared harness requirement).
"""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _review_step_harness import StepHarness, posix  # noqa: E402


class DiffBaseStepTest(StepHarness):
    SCRIPT = "resolve-diff-base"

    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.out_file = self.root / "github-output"
        self.out_file.write_bytes(b"")

    def git(self, *args):
        proc = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
             "-c", "commit.gpgsign=false", *args],
            cwd=self.repo, capture_output=True, text=True, check=True)
        return proc.stdout.strip()

    def commit(self, name):
        (self.repo / name).write_text(name, encoding="utf-8", newline="\n")
        self.git("add", name)
        self.git("commit", "-q", "-m", name)
        return self.git("rev-parse", "HEAD")

    def run_diff_base(self, base, head):
        return self.run_step({"BASE_SHA": base, "HEAD_SHA": head,
                              "GITHUB_OUTPUT": posix(self.out_file)},
                             cwd=self.repo)

    def output_lines(self):
        return self.out_file.read_bytes().decode("utf-8").split("\n")[:-1]

    def test_pr_behind_base_diffs_from_the_fork_point(self):
        fork = self.commit("fork")
        self.git("checkout", "-q", "-b", "pr")
        head = self.commit("pr-change")
        self.git("checkout", "-q", "-")
        base = self.commit("base-moved-on")
        self.assertNotEqual(fork, base)
        self.assertExit(self.run_diff_base(base, head), 0)
        self.assertEqual(self.output_lines(), [f"diff_base={fork}"])

    def test_up_to_date_pr_diffs_from_the_base_tip(self):
        base = self.commit("base")
        head = self.commit("pr-change")
        self.assertExit(self.run_diff_base(base, head), 0)
        self.assertEqual(self.output_lines(), [f"diff_base={base}"])

    def test_malformed_sha_fails_and_writes_nothing(self):
        good = self.commit("base")
        bad_values = ["", "HEAD", "abc123", good[:39], good.upper(), good + "0",
                      f"{good}; echo pwned", "--all"]
        for bad in bad_values:
            for base, head in ((bad, good), (good, bad)):
                with self.subTest(base=base, head=head):
                    self.assertExit(self.run_diff_base(base, head), 1)
                    self.assertIn("::error::", self.output)
                    self.assertEqual(self.out_file.read_bytes(), b"")

    def test_unrelated_histories_fall_back_to_the_base_tip_with_a_warning(self):
        head = self.commit("pr-change")
        self.git("checkout", "-q", "--orphan", "other")
        base = self.commit("unrelated-base")
        self.assertExit(self.run_diff_base(base, head), 0)
        self.assertEqual(self.output_lines(), [f"diff_base={base}"])
        self.assertIn("::warning::", self.output)

    def test_base_commit_missing_from_the_checkout_falls_back_with_a_warning(self):
        head = self.commit("pr-change")
        missing = "c" * 40
        self.assertExit(self.run_diff_base(missing, head), 0)
        self.assertEqual(self.output_lines(), [f"diff_base={missing}"])
        self.assertIn("::warning::", self.output)


if __name__ == "__main__":
    unittest.main()
