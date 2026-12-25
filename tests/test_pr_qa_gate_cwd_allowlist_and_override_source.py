"""End-to-end coverage for the three Minor findings of the second QA gate re-review
(docs/reports/2026-12-25-1207-post-build-qa-gate-rereview-2.md).

Fix A, cwd allowlist: the cwd tracker follows only the directory-changing forms it
understands. Anything else (PowerShell computed targets, ``(cd x)``,
``-StackName``, a bare ``Push-Location``, ``env -C``, glob targets, ``cd ~-``,
``pushd -n``) makes the cwd unknown. The "not in a git repo; not gating" allow
applies only when the command never changes directory. A directory-changing word
anywhere plus a non-repo final cwd denies with the unknown-cwd reason.

Fix B, override source: a ``QA-Override:`` counts only when it is in what feeds the
PR: the parsed ``--body`` value, the ``--body-file`` contents (including a
heredoc on stdin for ``--body-file -``), or a heredoc inside the ``--body``
value. A commit message, a heredoc fed to another command, and a ``bash -c``
string are not the PR body. Flags after a multi-line ``--body`` never pad the reason.

Layout (as in test_pr_qa_gate_cwd_and_inline_override.py): ``<tmp>/e2e`` is not a
repository (``GIT_CEILING_DIRECTORIES`` stops git at ``<tmp>``). ``e2e/repo`` has
no verdict, ``e2e/recorded`` has a PASS verdict, and ``e2e/other`` is a plain
directory. Every case goes through ``gate.evaluate`` (or the hook script on stdin)
and asserts the decision plus a stable reason substring.
"""
import json
import os
import subprocess
import sys

from _pr_qa_gate_fixture import SCRIPT, GateRepoCase, gate  # noqa: E402

GOOD = "long enough reason here please"  # 30 chars: a valid reason
UNKNOWN = "which repo"  # the unknown-cwd deny ("cannot tell which repo ...")
MISSING = "missing verdict"
SHORT = "too short"
NOT_GATING = "not in a git repo"


class _E2eCase(GateRepoCase):
    def setUp(self):
        super().setUp()
        os.environ["GIT_CEILING_DIRECTORIES"] = self.tmp.as_posix()
        self.parent = self.tmp / "e2e"
        self.repo = self.make_repo("e2e/repo")
        self.recorded = self.make_repo("e2e/recorded")
        self.record(repo=self.recorded)
        self.plain = self.parent / "other"
        self.plain.mkdir()
        self.assertEqual(gate.locate_store(self.parent), (None, None),
                         "fixture parent dir must not be inside a git repo")
        self.assertEqual(gate.locate_store(self.plain), (None, None))

    def assert_unknown_deny(self, event: dict) -> str:
        result, err = self.run_gate(event)
        self.assertIsInstance(result, str, f"expected deny, got allow; stderr: {err!r}")
        self.assertIn(UNKNOWN, result.lower())
        self.assertNotIn(NOT_GATING, err)
        return result

    def assert_nothing_logged(self) -> None:
        for repo in (self.repo, self.recorded):
            self.assertEqual(self.override_lines(repo), [], f"override logged in {repo}")

    def hook(self, event: dict) -> dict | None:
        """Run the real hook process; return hookSpecificOutput or None on allow."""
        proc = subprocess.run([sys.executable, str(SCRIPT)],
                              input=json.dumps(event).encode("utf-8"),
                              capture_output=True, timeout=60, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return None
        return json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]


# --- Fix A: forms the tracker does not understand are unknown ---------------------
class PowerShellUnfollowedFormsTest(_E2eCase):

    def test_computed_and_grouped_targets_from_a_non_repo_deny(self):
        for cmd in ("Set-Location (Join-Path $PWD 'repo'); gh pr create --fill",
                    "cd (Resolve-Path repo); gh pr create --fill",
                    "(cd repo); gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.parent, tool="PowerShell"))

    def test_push_location_stack_name_denies(self):
        self.assert_unknown_deny(self.bash(
            "Push-Location -StackName s repo; gh pr create --fill",
            cwd=self.parent, tool="PowerShell"))

    def test_bare_push_location_after_a_push_denies(self):
        self.assert_unknown_deny(self.bash(
            "Push-Location repo; Push-Location; gh pr create --fill",
            cwd=self.parent, tool="PowerShell"))

    def test_computed_target_into_a_recorded_repo_still_denies(self):
        # The recorded PASS must not be borrowed through a path the gate cannot read.
        self.assert_unknown_deny(self.bash(
            "Set-Location (Join-Path $PWD 'recorded'); gh pr create --fill",
            cwd=self.parent, tool="PowerShell"))

    def test_hook_script_denies_set_location_join_path(self):
        out = self.hook(self.bash("Set-Location (Join-Path $PWD 'repo'); gh pr create --fill",
                                  cwd=self.parent, tool="PowerShell"))
        self.assertIsNotNone(out, "expected deny JSON from the hook, got allow")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(UNKNOWN, out["permissionDecisionReason"].lower())


class BashUnfollowedFormsTest(_E2eCase):

    def test_env_chdir_denies(self):
        for cmd in ("env -C repo gh pr create --fill",
                    "env --chdir=repo gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.parent))

    def test_glob_target_denies(self):
        for cmd in ("cd rep* && gh pr create --fill",
                    "cd re?o && gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.parent))

    def test_cd_oldpwd_tilde_denies(self):
        self.assert_unknown_deny(self.bash("cd repo && cd ~- && gh pr create --fill",
                                           cwd=self.parent))

    def test_pushd_no_change_denies(self):
        self.assert_unknown_deny(self.bash("pushd -n repo && gh pr create --fill",
                                           cwd=self.parent))

    def test_hook_script_denies_a_glob_cd(self):
        out = self.hook(self.bash("cd rep* && gh pr create --fill", cwd=self.parent))
        self.assertIsNotNone(out, "expected deny JSON from the hook, got allow")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(UNKNOWN, out["permissionDecisionReason"].lower())


class NonRepoBackstopTest(_E2eCase):

    def test_cd_into_a_plain_dir_denies(self):
        for cmd in ("cd other && gh pr create --fill",
                    f'cd "{self.plain.as_posix()}" && gh pr create --fill',
                    "pushd other; gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.parent))

    def test_powershell_set_location_into_a_plain_dir_denies(self):
        self.assert_unknown_deny(self.bash("Set-Location other; gh pr create --fill",
                                           cwd=self.parent, tool="PowerShell"))

    def test_cd_out_of_a_repo_into_a_plain_dir_denies(self):
        self.assert_unknown_deny(self.bash("cd ../other && gh pr create --fill"))

    def test_no_directory_change_in_a_plain_dir_still_allows(self):
        for tool in ("Bash", "PowerShell"):
            with self.subTest(tool=tool):
                err = self.assert_allow(self.bash("gh pr create --fill", cwd=self.plain,
                                                  tool=tool))
                self.assertIn(NOT_GATING, err)


class FollowedFormsControlTest(_E2eCase):

    def test_absolute_cd_into_a_recorded_repo_allows(self):
        rec = self.recorded.as_posix()
        for cmd in (f"cd {rec} && gh pr create --fill",
                    f'cd "{rec}" && gh pr create --fill',
                    f'cd -P "{rec}" && gh pr create --fill'):
            with self.subTest(cmd=cmd):
                err = self.assert_allow(self.bash(cmd, cwd=self.parent))
                self.assertNotIn(NOT_GATING, err)

    def test_powershell_set_location_path_into_a_recorded_repo_allows(self):
        cmd = f'Set-Location -Path "{self.recorded.as_posix()}"; gh pr create --fill'
        err = self.assert_allow(self.bash(cmd, cwd=self.parent, tool="PowerShell"))
        self.assertNotIn(NOT_GATING, err)

    def test_relative_cd_into_an_unrecorded_repo_denies_for_missing_verdict(self):
        reason = self.assert_deny(self.bash("cd repo && gh pr create --fill",
                                            cwd=self.parent), MISSING)
        self.assertNotIn(UNKNOWN, reason.lower())

    def test_relative_cd_into_the_recorded_repo_allows(self):
        err = self.assert_allow(self.bash("cd recorded && gh pr create --fill",
                                          cwd=self.parent))
        self.assertNotIn(NOT_GATING, err)

    def test_unknown_cwd_with_a_valid_override_allows_unlogged(self):
        body = f'--title t --body "QA-Override: {GOOD}"'
        for cmd, tool in ((f"cd rep* && gh pr create {body}", "Bash"),
                          (f"env -C repo gh pr create {body}", "Bash"),
                          (f"Set-Location (Join-Path $PWD 'repo'); gh pr create {body}",
                           "PowerShell")):
            with self.subTest(cmd=cmd):
                self.assert_allow(self.bash(cmd, cwd=self.parent, tool=tool))
        self.assert_nothing_logged()

    def test_unknown_cwd_with_a_short_override_denies_as_too_short(self):
        self.assert_deny(self.bash('cd rep* && gh pr create --title t --body "QA-Override: ok"',
                                   cwd=self.parent), SHORT)


# --- Fix B: the override is read only from what feeds the PR ----------------------
class MultilineBodyPaddingTest(_E2eCase):

    def test_flags_after_a_multiline_body_do_not_pad_a_short_reason(self):
        for cmd in ('gh pr create --title "Fix" --body "## Summary\n\nDone.\n\n'
                    'QA-Override: yes" --base main',
                    'gh pr create --body "Summary\nQA-Override: ok" --title "Fix the parser bug"',
                    "gh pr create -b 'Summary\n\nQA-Override: yes' --base main --fill"):
            with self.subTest(cmd=cmd):
                self.assert_deny(self.bash(cmd), SHORT)
        self.assert_nothing_logged()

    def test_multiline_body_with_a_valid_reason_logs_only_the_reason(self):
        cmd = (f'gh pr create --title "Fix" --body "## Summary\n\nDone.\n\n'
               f'QA-Override: {GOOD}" --base main')
        self.assert_allow(self.bash(cmd))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["reason"], GOOD)
        self.assertNotIn("--base", lines[0]["reason"])

    def test_hook_script_denies_a_padded_short_reason(self):
        out = self.hook(self.bash('gh pr create --title "Fix" --body "## Summary\n\nDone.\n\n'
                                  'QA-Override: yes" --base main'))
        self.assertIsNotNone(out, "expected deny JSON from the hook, got allow")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(SHORT, out["permissionDecisionReason"].lower())
        self.assert_nothing_logged()


class NonPrOverrideSourcesTest(_E2eCase):

    def test_commit_message_override_does_not_count(self):
        for cmd in (f'git commit -m "x\n\nQA-Override: {GOOD}" && gh pr create --fill',
                    f"git commit -m 'x\n\nQA-Override: {GOOD}'; gh pr create --fill"):
            with self.subTest(cmd=cmd):
                reason = self.assert_deny(self.bash(cmd), MISSING)
                self.assertNotIn(SHORT, reason.lower())
        self.assert_nothing_logged()

    def test_commit_heredoc_override_does_not_count(self):
        cmd = f"git commit -F - <<'EOF'\nQA-Override: {GOOD}\nEOF\ngh pr create --fill"
        self.assert_deny(self.bash(cmd), MISSING)
        self.assert_nothing_logged()

    def test_multiline_bash_c_override_does_not_count(self):
        for cmd in (f"bash -c 'gh pr create --fill --body \"x\nQA-Override: {GOOD}\"'",
                    f"bash -c 'gh pr create --fill --body \"QA-Override: {GOOD}\"'"):
            with self.subTest(cmd=cmd):
                self.assert_deny(self.bash(cmd))
        self.assert_nothing_logged()


class PrFedOverrideSourcesTest(_E2eCase):

    def test_body_file_stdin_heredoc_override_allows(self):
        cmd = f"gh pr create --title t --body-file - <<'EOF'\nQA-Override: {GOOD}\nEOF"
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_body_command_substitution_heredoc_override_allows(self):
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               f"Summary\n\nQA-Override: {GOOD}\nEOF\n)\"")
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_body_heredoc_with_flags_after_logs_only_the_reason(self):
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               f"Summary\n\nQA-Override: {GOOD}\nEOF\n)\" --base main")
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])


class BodyFileUnderUnknownCwdTest(_E2eCase):

    def setUp(self):
        super().setUp()
        self.body = self.repo / "b.md"  # untracked; next to the event cwd
        self.body.write_text(f"Summary\n\nQA-Override: {GOOD}\n", encoding="utf-8",
                             newline="\n")

    def test_relative_body_file_after_an_unknown_cd_denies(self):
        # Documented: after an unknowable `cd`, use an inline body or an absolute path.
        self.assert_unknown_deny(self.bash('cd "$X" && gh pr create --title t --body-file b.md'))
        self.assert_nothing_logged()

    def test_absolute_body_file_after_an_unknown_cd_allows_unlogged(self):
        cmd = f'cd "$X" && gh pr create --title t --body-file "{self.body.as_posix()}"'
        self.assert_allow(self.bash(cmd))
        self.assert_nothing_logged()

    def test_relative_body_file_with_a_known_cwd_allows(self):
        # Control: a relative body file is read against a tracked cwd.
        self.assert_allow(self.bash("gh pr create --title t --body-file b.md"))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])
