"""Fixture matrix for hooks/pr_qa_gate.py (plan post-build-qa.md, TA3).

Row numbers in the test names refer to the TA3 table. The body / override rows
(17-21, 26, 32-35) live in test_pr_qa_gate_bodies.py; both share
_pr_qa_gate_fixture.py.
"""
import io
import json
import subprocess
import sys
import unittest
from unittest import mock

from _pr_qa_gate_fixture import SCRIPT, GateRepoCase, gate, git  # noqa: E402


class PrefilterTest(GateRepoCase):
    """Rows 1-3, 36-38: commands that do not open a PR are left alone."""

    def test_row01_grep_mentioning_gh_pr_create_is_allowed(self):
        self.assert_allow(self.bash('grep -r "gh pr create" docs/'))

    def test_row02_commit_message_mentioning_gh_pr_create_is_allowed(self):
        self.assert_allow(self.bash('git commit -m "run gh pr create later"'))

    def test_row03_ls_never_reaches_the_parser(self):
        with self.no_parse_no_git() as mocks:
            self.assertIsNone(gate.evaluate(self.bash("ls -la")))
        for name, m in mocks.items():
            self.assertFalse(m.called, f"{name} was called")

    def test_row36_gh_pr_view_makes_no_git_call(self):
        with self.no_parse_no_git() as mocks:
            self.assertIsNone(gate.evaluate(self.bash("gh pr view 12")))
        self.assertFalse(mocks["subprocess.run"].called)
        self.assertFalse(mocks["subprocess.Popen"].called)

    def test_row37_gh_pr_create_help_is_allowed(self):
        self.assert_allow(self.bash("gh pr create --help"))

    def test_row38_cd_and_ls_never_reaches_the_parser(self):
        with self.no_parse_no_git() as mocks:
            self.assertIsNone(gate.evaluate(self.bash("cd ~/github/x && ls")))
        for name, m in mocks.items():
            self.assertFalse(m.called, f"{name} was called")

    def test_other_gh_subcommands_never_reach_the_parser(self):
        for cmd in ("gh pr list", "gh pr merge 3 --squash", "gh pr checks 3",
                    "git log --grep pr"):
            with self.subTest(cmd=cmd), self.no_parse_no_git() as mocks:
                self.assertIsNone(gate.evaluate(self.bash(cmd)))
                self.assertFalse(any(m.called for m in mocks.values()))


class VerdictRecordTest(GateRepoCase):
    """Rows 4-8, 22: the head tree's recorded verdict decides."""

    def test_row04_no_record_denies_with_missing_verdict(self):
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row04_deny_names_the_tree_and_commit(self):
        reason = self.assert_deny(self.bash("gh pr create --title t --body b"))
        self.assertIn(self.rev("HEAD^{tree}"), reason)
        self.assertIn(self.rev(), reason)

    def test_row05_pass_record_for_head_tree_allows(self):
        self.record(verdict="PASS")
        self.assert_allow(self.bash("gh pr create --title t --body b"))

    def test_row06_pass_with_findings_record_allows(self):
        self.record(verdict="PASS_WITH_FINDINGS")
        self.assert_allow(self.bash("gh pr create --title t --body b"))

    def test_row07_fail_record_denies_and_names_the_report(self):
        report = self.record(verdict="FAIL")
        reason = self.assert_deny(self.bash("gh pr create --title t --body b"), "FAIL")
        self.assertIn(str(report), reason)

    def test_row08_report_verdict_mismatch_denies(self):
        self.record(verdict="PASS", header={"verdict": "FAIL"})
        self.assert_deny(self.bash("gh pr create --title t --body b"))

    def test_row08_report_tree_mismatch_denies(self):
        self.record(verdict="PASS", header={"tree": "0" * 40})
        self.assert_deny(self.bash("gh pr create --title t --body b"))

    def test_row08_report_commit_mismatch_denies(self):
        self.record(verdict="PASS", header={"commit": "f" * 40})
        self.assert_deny(self.bash("gh pr create --title t --body b"))

    def test_row08_missing_report_denies(self):
        self.record(verdict="PASS", write_report=False)
        self.assert_deny(self.bash("gh pr create --title t --body b"))

    def test_record_for_an_older_tree_does_not_cover_a_new_source_commit(self):
        self.record(verdict="PASS")
        self.commit(self.repo, {"src/app.py": "print('changed after review')\n"}, "more")
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row22_draft_without_record_denies(self):
        for flag in ("--draft", "-d"):
            with self.subTest(flag=flag):
                self.assert_deny(self.bash(f"gh pr create {flag} --title t --body b"),
                                 "missing verdict")

    def test_row22_draft_with_pass_record_allows(self):
        self.record()
        self.assert_allow(self.bash("gh pr create --draft --title t --body b"))


class WhereAndWhichHeadTest(GateRepoCase):
    """Rows 9-12, 28: the gate evaluates the repo and head the PR really uses."""

    def setUp(self):
        super().setUp()
        self.other = self.make_repo("other")
        self.commit(self.other, {"src/app.py": "print('other')\n"}, "other work")

    def test_row09_cd_into_other_repo_is_evaluated_there(self):
        self.record(repo=self.repo)  # the event cwd is covered, the target is not
        cmd = f'cd "{self.other.as_posix()}" && gh pr create --title t --body b'
        self.assert_deny(self.bash(cmd, cwd=self.repo), "missing verdict")

    def test_row09_cd_into_recorded_repo_is_allowed_from_unrecorded_cwd(self):
        self.record(repo=self.other)
        cmd = f'cd "{self.other.as_posix()}" && gh pr create --title t --body b'
        self.assert_allow(self.bash(cmd, cwd=self.repo))

    def test_row10_powershell_set_location_is_evaluated_there(self):
        cmd = f"Set-Location {self.other}; gh.exe pr create --title t --body b"
        self.assert_deny(self.bash(cmd, cwd=self.repo, tool="PowerShell"),
                         "missing verdict")
        self.record(repo=self.other)
        self.assert_allow(self.bash(cmd, cwd=self.repo, tool="PowerShell"))

    def test_row10_powershell_set_location_ignores_record_of_event_cwd(self):
        self.record(repo=self.repo)
        cmd = f"Set-Location {self.other}; gh.exe pr create --title t --body b"
        self.assert_deny(self.bash(cmd, cwd=self.repo, tool="PowerShell"))

    def _stack_docs_on_feat_a(self) -> None:
        self.branch("feat-a")
        self.commit(self.repo, {"src/app.py": "print('feat-a')\n"}, "feat-a work")
        self.branch("feat-b", "feat-a")
        self.commit(self.repo, {"docs/notes.md": "# notes\n"}, "docs only")

    def test_row11_stacked_base_local_only_with_docs_delta_allows(self):
        self._stack_docs_on_feat_a()
        self.assert_allow(self.bash("gh pr create --base feat-a --title t --body b"))

    def test_row11_stacked_base_on_origin_only_with_docs_delta_allows(self):
        self._stack_docs_on_feat_a()
        git(self.repo, "push", "-q", "origin", "feat-a")
        git(self.repo, "branch", "-q", "-D", "feat-a")
        self.assert_allow(self.bash("gh pr create --base feat-a --title t --body b"))

    def test_row11_same_stack_against_main_denies(self):
        self._stack_docs_on_feat_a()
        self.assert_deny(self.bash("gh pr create --base main --title t --body b"),
                         "missing verdict")

    def test_row11_unresolvable_named_base_gives_no_exemption(self):
        self.branch("docs-only")
        self.commit(self.repo, {"docs/guide.md": "# guide\n"}, "docs")
        self.assert_deny(self.bash("gh pr create --base no-such-branch --title t"))

    def test_row12_head_flag_uses_that_branchs_record(self):
        self.branch("feat-b")
        self.commit(self.repo, {"src/app.py": "print('feat-b')\n"}, "feat-b work")
        self.record("feat-b")
        git(self.repo, "checkout", "-q", "feature")
        self.assert_allow(self.bash("gh pr create --head feat-b --title t --body b"))
        self.assert_allow(self.bash("gh pr create -H me:feat-b --title t --body b"))

    def test_row12_head_flag_denies_when_only_checked_out_head_has_record(self):
        self.branch("feat-b")
        self.commit(self.repo, {"src/app.py": "print('feat-b')\n"}, "feat-b work")
        git(self.repo, "checkout", "-q", "feature")
        self.record("HEAD")
        self.assert_deny(self.bash("gh pr create --head feat-b --title t --body b"),
                         "missing verdict")

    def test_row28_unresolvable_head_denies_and_names_the_override(self):
        self.record()
        reason = self.assert_deny(
            self.bash("gh pr create --head nowhere-at-all --title t --body b"))
        self.assertIn("nowhere-at-all", reason)
        self.assertIn("QA-Override", reason)

    def _head_branch(self, name: str) -> None:
        """A branch one source commit past main, recorded, then back on feature."""
        self.branch(name)
        self.commit(self.repo, {"src/app.py": f"print('{name}')\n"}, f"{name} work")
        self.record(name)
        git(self.repo, "checkout", "-q", "feature")

    def test_head_origin_prefix_resolves_remote_tracking_branch(self):
        self._head_branch("feat-r")
        git(self.repo, "push", "-q", "origin", "feat-r")
        git(self.repo, "branch", "-q", "-D", "feat-r")
        self.assert_allow(self.bash("gh pr create --head origin/feat-r --title t --body b"))

    def test_head_refs_heads_prefix_resolves_local_branch(self):
        self._head_branch("feat-h")
        self.assert_allow(self.bash("gh pr create --head refs/heads/feat-h --title t --body b"))

    def test_head_full_sha_resolves_to_that_commit(self):
        self._head_branch("feat-s")
        sha = self.rev("feat-s")
        self.assert_allow(self.bash(f"gh pr create --head {sha} --title t --body b"))
        self.assert_allow(self.bash(f"gh pr create --head {sha[:12]} --title t --body b"))

    def test_head_bare_name_prefers_local_branch_over_origin(self):
        self.branch("feat-l")
        self.commit(self.repo, {"src/app.py": "print('pushed')\n"}, "pushed work")
        git(self.repo, "push", "-q", "origin", "feat-l")
        self.commit(self.repo, {"src/app.py": "print('local only')\n"}, "local work")
        self.record("feat-l")  # the record covers the local tip, not origin/feat-l
        git(self.repo, "checkout", "-q", "feature")
        self.assert_allow(self.bash("gh pr create --head feat-l --title t --body b"))

    def test_unresolvable_head_forms_deny_and_name_the_value(self):
        self.record()
        for head in ("origin/no-such", "refs/heads/no-such", "0123456789abcdef"):
            with self.subTest(head=head):
                reason = self.assert_deny(
                    self.bash(f"gh pr create --head {head} --title t --body b"),
                    "cannot resolve the PR head")
                self.assertIn(f"'{head}'", reason)


class ExemptDeltaTest(GateRepoCase):
    """Rows 13-16, 30-31: exempt prose deltas and report-only commits."""

    def _branch_with(self, files: dict) -> None:
        self.branch("topic")
        self.commit(self.repo, files, "topic")

    def test_row13_harvest_shape_delta_allows(self):
        self._branch_with({"memory/learned.json": "{}\n",
                           ".sisyphus/plans/p.md": "# plan\n", "docs/x.md": "# x\n"})
        self.assert_allow(self.bash("gh pr create --base main --title t --body b"))
        self.assert_allow(self.bash("gh pr create --title t --body b"))

    def test_row14_src_readme_without_record_denies(self):
        self._branch_with({"src/readme.md": "# not docs\n"})
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row15_rename_from_src_into_docs_denies(self):
        self.branch("topic")
        (self.repo / "docs").mkdir()
        git(self.repo, "mv", "src/a.py", "docs/a.md")
        git(self.repo, "commit", "-q", "-m", "move")
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row16_report_only_commit_on_pass_recorded_commit_allows(self):
        report = self.record(verdict="PASS")
        rel = report.relative_to(self.repo).as_posix()
        self.commit(self.repo, {rel: report.read_text(encoding="utf-8")}, "add report")
        self.assert_allow(self.bash("gh pr create --title t --body b"))

    def test_row16_report_only_commit_on_fail_recorded_commit_denies(self):
        report = self.record(verdict="FAIL")
        rel = report.relative_to(self.repo).as_posix()
        self.commit(self.repo, {rel: report.read_text(encoding="utf-8")}, "add report")
        reason = self.assert_deny(self.bash("gh pr create --title t --body b"), "FAIL")
        self.assertIn(str(report), reason)

    def test_row16_source_commit_on_pass_recorded_commit_denies(self):
        self.record(verdict="PASS")
        self.commit(self.repo, {"docs/notes.md": "# n\n", "src/new.py": "X = 1\n"},
                    "not report-only")
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row30_docs_tsx_without_record_denies(self):
        self._branch_with({"docs/app.tsx": "export {};\n"})
        self.assert_deny(self.bash("gh pr create --title t --body b"), "missing verdict")

    def test_row31_docs_markdown_only_allows(self):
        self._branch_with({"docs/guide.md": "# guide\n"})
        self.assert_allow(self.bash("gh pr create --title t --body b"))


class OtherShapesTest(GateRepoCase):
    """Rows 23-25, 27 and the parser-failure contract."""

    def test_row23_cwd_outside_git_allows_with_stderr_note(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        with mock.patch.dict("os.environ", {"GIT_CEILING_DIRECTORIES": self.tmp.as_posix()}):
            self.assertEqual(gate.locate_store(plain), (None, None), "fixture dir is inside a repo")
            err = self.assert_allow(self.bash("gh pr create --title t --body b", cwd=plain))
        self.assertIn("not in a git repo", err)

    def test_row23_cwd_outside_git_with_override_writes_no_log(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        cmd = 'gh pr create --title t --body "QA-Override: user said ship it right now"'
        with mock.patch.dict("os.environ", {"GIT_CEILING_DIRECTORIES": self.tmp.as_posix()}), \
                mock.patch.object(gate, "append_override",
                                  wraps=gate.append_override) as append:
            self.assert_allow(self.bash(cmd, cwd=plain))
        append.assert_not_called()
        self.assertEqual(list(self.tmp.rglob("overrides.log")), [])

    def test_git_error_on_cwd_denies_instead_of_allowing(self):
        for cause in ("git timed out after 3s",
                      "fatal: detected dubious ownership in repository at 'x'"):
            with self.subTest(cause=cause), mock.patch.object(
                    gate, "locate_store", return_value=(None, cause)):
                reason = self.assert_deny(self.bash("gh pr create --title t --body b"),
                                          "could not determine whether")
                self.assertIn(cause, reason)
                self.assertIn(str(self.repo), reason)

    def test_missing_cwd_denies(self):
        gone = self.tmp / "no-such-dir"
        reason = self.assert_deny(self.bash("gh pr create --title t --body b", cwd=gone),
                                  "could not determine whether")
        self.assertIn("not a directory", reason)

    def test_git_timeout_denies_via_real_run(self):
        boom = subprocess.TimeoutExpired(cmd="git", timeout=3)
        with mock.patch("subprocess.run", side_effect=boom):
            self.assert_deny(self.bash("gh pr create --title t --body b"),
                             "could not determine whether", "timed out")

    def test_git_error_with_valid_override_allows_and_notes_no_log(self):
        cmd = 'gh pr create --title t --body "QA-Override: user said ship it right now"'
        with mock.patch.object(gate, "locate_store", return_value=(None, "git timed out")):
            err = self.assert_allow(self.bash(cmd))
        self.assertIn("not logged", err)

    def test_row24_gh_api_pulls_post_is_gated_like_pr_create(self):
        self.branch("x")
        self.commit(self.repo, {"src/app.py": "print('x')\n"}, "x work")
        git(self.repo, "checkout", "-q", "feature")
        cmd = "gh api repos/o/r/pulls -f head=x -f base=main -f title=t"
        self.assert_deny(self.bash(cmd), "missing verdict")
        self.record("x")
        self.assert_allow(self.bash(cmd))

    def test_row25_gh_api_pulls_get_is_allowed(self):
        self.assert_allow(self.bash("gh api repos/o/r/pulls"))

    def test_row27_unbalanced_quotes_without_record_denies(self):
        self.assert_deny(self.bash('gh pr create --title "unterminated --body b'))

    def test_row27_unbalanced_quotes_with_head_record_allows(self):
        self.record()
        self.assert_allow(self.bash('gh pr create --title "unterminated --body b'))

    def test_unexpected_parser_error_fails_closed_with_stderr_note(self):
        with mock.patch.object(gate, "parse", side_effect=RuntimeError("boom")):
            result, err = self.run_gate(self.bash("gh pr create --title t --body b"))
        self.assertIsInstance(result, str)
        self.assertIn("missing verdict", result)
        self.assertIn("parser error", err)
        self.assertIn("boom", err)


class MainEntryTest(GateRepoCase):
    """Row 29 and the stdout / exit-code contract of main()."""

    def _run(self, stdin_text: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT)],
                              input=stdin_text.encode("utf-8"),
                              capture_output=True, timeout=60, check=False)

    def test_row29_malformed_stdin_exits_2(self):
        for text in ("{not json", "[1, 2]", ""):
            with self.subTest(stdin=text):
                self.assertEqual(self._run(text).returncode, 2)

    def test_deny_prints_hook_json_and_exits_0(self):
        proc = self._run(json.dumps(self.bash("gh pr create --title t --body b")))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("missing verdict", out["permissionDecisionReason"])

    def test_allow_prints_nothing_and_exits_0(self):
        self.record()
        proc = self._run(json.dumps(self.bash("gh pr create --title t --body b")))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), b"")

    def test_non_pr_command_prints_nothing_and_exits_0(self):
        proc = self._run(json.dumps(self.bash("ls -la")))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, b""))

    def test_internal_error_after_identification_exits_2(self):
        event = json.dumps(self.bash("gh pr create --title t --body b"))
        with mock.patch.object(gate, "_evaluate_head", side_effect=RuntimeError("x")), \
                mock.patch("sys.stdin", io.StringIO(event)), \
                mock.patch("sys.stdout", io.StringIO()) as out, \
                mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(gate.main(), 2)
        self.assertEqual(out.getvalue().strip(), "")


if __name__ == "__main__":
    unittest.main()
