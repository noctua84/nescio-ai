"""End-to-end coverage for the two Minor findings of the QA gate re-review
(docs/reports/2026-12-24-1614-post-build-qa-gate-rereview.md).

1. Inline ``--body`` / ``-b`` override: the reason is the parsed ``--body`` value,
   read with the line-start rule only. Flags after the value never pad a short
   reason past the 15-character floor, and a body that only *mentions* the syntax
   mid-line (in prose or inline code) is not an override.
2. Unknown cwd: a ``cd`` / ``pushd`` the parser cannot resolve (``$VAR``, ``-``,
   ``popd`` with nothing pushed) leaves the cwd unknown. An unknown cwd never takes
   the "not in a git repo; not gating" allow: the gate denies because it cannot
   tell which repo the command runs in. ``popd`` / ``Pop-Location`` return to the
   directory the matching push left, and an absolute ``cd`` makes the cwd known again.

Layout: ``<tmp>/e2e`` is not a repository (``GIT_CEILING_DIRECTORIES`` stops git
at ``<tmp>``); ``<tmp>/e2e/repo`` is the fixture repo with no verdict recorded, and
``<tmp>/e2e/other`` is a plain directory. Every case goes through ``gate.evaluate``
(or the hook script on stdin) and asserts the decision plus a stable reason substring.
"""
import json
import os
import subprocess
import sys

from _pr_qa_gate_fixture import SCRIPT, GateRepoCase, gate  # noqa: E402

GOOD = "reviewed by hand, CI green"  # 26 chars: a valid reason
UNKNOWN = "which repo"  # the unknown-cwd deny ("cannot tell which repo ...")
MISSING = "missing verdict"


class _E2eCase(GateRepoCase):
    def setUp(self):
        super().setUp()
        os.environ["GIT_CEILING_DIRECTORIES"] = self.tmp.as_posix()
        self.parent = self.tmp / "e2e"
        self.repo = self.make_repo("e2e/repo")
        self.plain = self.parent / "other"
        self.plain.mkdir()
        self.assertEqual(gate.locate_store(self.parent), (None, None),
                         "fixture parent dir must not be inside a git repo")
        self.assertEqual(gate.locate_store(self.plain), (None, None))

    def assert_no_override_logged(self) -> None:
        self.assertEqual(self.override_lines(), [])


# --- Fix 1: inline --body override ------------------------------------------------
class InlineBodyOverrideTest(_E2eCase):

    def test_trailing_flags_do_not_pad_a_short_reason(self):
        for cmd in ('gh pr create --body "QA-Override: ok" --title "Fix the parser bug"',
                    "gh pr create -b 'QA-Override: yes' --base main --fill",
                    'gh pr create --body="QA-Override: ok" --base main --title t'):
            with self.subTest(cmd=cmd):
                self.assert_deny(self.bash(cmd), "too short")
        self.assert_no_override_logged()

    def test_flag_order_does_not_change_the_short_reason_verdict(self):
        # Control from the report: --body last was already denied as too short.
        self.assert_deny(self.bash('gh pr create --title "Fix the parser bug" '
                                   '--body "QA-Override: ok"'), "too short")
        self.assert_no_override_logged()

    def test_body_last_with_valid_reason_allows_and_logs(self):
        self.assert_allow(self.bash(f'gh pr create --title "x" --body "QA-Override: {GOOD}"'))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["reason"], GOOD)

    def test_body_first_logs_only_the_body_reason(self):
        self.assert_allow(self.bash(f'gh pr create --body "QA-Override: {GOOD}" --title "x"'))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertNotIn("--title", lines[0]["reason"])
        self.assertNotIn('"', lines[0]["reason"])
        self.assertEqual(lines[0]["reason"], GOOD)

    def test_short_b_flag_with_valid_reason_allows(self):
        self.assert_allow(self.bash(f"gh pr create -b 'QA-Override: {GOOD}' --base main --fill"))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["reason"], GOOD)

    def test_echo_command_substitution_body_allows(self):
        self.assert_allow(self.bash(
            f"gh pr create --body \"$(echo 'QA-Override: {GOOD}')\" --title x"))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["reason"], GOOD)

    def test_override_on_its_own_line_inside_a_multiline_body_allows(self):
        self.assert_allow(self.bash(
            f'gh pr create --title t --body "Summary of the change\n\nQA-Override: {GOOD}"'))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_heredoc_body_override_still_counts(self):
        # Heredoc bodies are blanked before tokenising; the raw-text search must stay.
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               f"Summary line\nQA-Override: {GOOD}\nEOF\n)\"")
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_body_that_mentions_the_syntax_mid_line_does_not_count(self):
        for cmd in (
                "gh pr create --title t --body \"Use `gh pr create --body "
                "'QA-Override: reviewed manually ok'` to bypass\"",
                "gh pr create --title t --body 'Docs: run `gh pr create --body "
                "\"QA-Override: quote the user words here\"` to bypass.'",
                f'gh pr create --title t --body "See the gate docs. QA-Override: {GOOD}"'):
            with self.subTest(cmd=cmd):
                reason = self.assert_deny(self.bash(cmd), MISSING)
                self.assertNotIn("too short", reason)
        self.assert_no_override_logged()


# --- Fix 2: unknown cwd -----------------------------------------------------------
class UnknownCwdTest(_E2eCase):

    def test_cd_into_a_variable_from_a_non_repo_denies(self):
        for cmd in ('cd "$PWD/repo" && gh pr create --fill',
                    'cd "$REPO"; gh pr create --fill',
                    "cd $HOME/x && gh pr new --fill"):
            with self.subTest(cmd=cmd):
                result, err = self.run_gate(self.bash(cmd, cwd=self.parent))
                self.assertIsInstance(result, str, f"expected deny, got allow; stderr: {err}")
                self.assertIn(UNKNOWN, result.lower())
                self.assertNotIn("not in a git repo", err)

    def test_cd_dash_from_a_non_repo_denies(self):
        self.assert_deny(self.bash("cd - && gh pr create --fill", cwd=self.parent), UNKNOWN)

    def test_popd_without_pushd_denies_as_unknown(self):
        for cmd in ("popd; gh pr create --fill", "popd && gh pr new --fill"):
            with self.subTest(cmd=cmd):
                self.assert_deny(self.bash(cmd, cwd=self.parent), UNKNOWN)

    def test_relative_cd_after_an_unknown_cd_stays_unknown(self):
        # parent/repo is recorded, but `$X/repo` could be any repo: still unknown.
        self.record()
        self.assert_deny(self.bash('cd "$X"; cd repo; gh pr create --fill', cwd=self.parent),
                         UNKNOWN)

    def test_unknown_cwd_with_a_valid_override_allows(self):
        cmd = f'cd "$PWD/repo" && gh pr create --title t --body "QA-Override: {GOOD}"'
        self.assert_allow(self.bash(cmd, cwd=self.parent))

    def test_unknown_cwd_with_a_short_override_denies_as_too_short(self):
        cmd = 'cd "$PWD/repo" && gh pr create --title t --body "QA-Override: ok"'
        self.assert_deny(self.bash(cmd, cwd=self.parent), "too short")

    def test_hook_script_denies_cd_into_a_variable(self):
        # The real process boundary for the headline repro.
        event = self.bash('cd "$PWD/repo" && gh pr create --fill', cwd=self.parent)
        proc = subprocess.run([sys.executable, str(SCRIPT)],
                              input=json.dumps(event).encode("utf-8"),
                              capture_output=True, timeout=60, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip(), f"expected deny JSON, got allow; "
                                             f"stderr: {proc.stderr!r}")
        out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(UNKNOWN, out["permissionDecisionReason"].lower())


class PushdPopdTest(_E2eCase):

    def setUp(self):
        super().setUp()
        self.recorded = self.make_repo("e2e/recorded")
        self.record(repo=self.recorded)  # a PASS here must never be borrowed

    def test_pushd_then_popd_returns_to_the_session_repo(self):
        for cmd in ("pushd ../other; popd; gh pr create --fill",
                    "pushd ../other && popd && gh pr create --fill",
                    "pushd ../recorded; popd; gh pr create --fill"):
            with self.subTest(cmd=cmd):
                reason = self.assert_deny(self.bash(cmd), MISSING)
                self.assertNotIn(UNKNOWN, reason.lower())

    def test_popd_returns_to_the_directory_the_matching_pushd_left(self):
        cmd = "pushd repo; pushd ../recorded; popd; gh pr create --fill"
        self.assert_deny(self.bash(cmd, cwd=self.parent), MISSING)

    def test_pushd_popd_with_recorded_session_repo_allows(self):
        self.record()
        err = self.assert_allow(self.bash("pushd ../other; popd; gh pr create --fill"))
        self.assertNotIn("not in a git repo", err)

    def test_powershell_push_pop_location_mirrors_bash(self):
        for cmd in ("Push-Location ..; Pop-Location; gh pr create --fill",
                    "Push-Location ../recorded; Pop-Location; gh pr create --fill",
                    "pushd ..; popd; gh pr create --fill"):
            with self.subTest(cmd=cmd):
                reason = self.assert_deny(self.bash(cmd, tool="PowerShell"), MISSING)
                self.assertNotIn(UNKNOWN, reason.lower())

    def test_powershell_pop_location_without_push_denies_as_unknown(self):
        self.assert_deny(self.bash("Pop-Location; gh pr create --fill", cwd=self.parent,
                                   tool="PowerShell"), UNKNOWN)

    def test_powershell_set_location_into_a_variable_denies_as_unknown(self):
        self.assert_deny(self.bash('Set-Location "$PWD/repo"; gh pr create --fill',
                                   cwd=self.parent, tool="PowerShell"), UNKNOWN)


class LiteralCdStillTrackedTest(_E2eCase):

    def test_absolute_cd_into_a_recorded_repo_allows(self):
        self.record()
        for cmd in (f"cd {self.repo.as_posix()} && gh pr create --fill",
                    f'cd "{self.repo.as_posix()}"; gh pr create --fill'):
            with self.subTest(cmd=cmd):
                err = self.assert_allow(self.bash(cmd, cwd=self.parent))
                self.assertNotIn("not in a git repo", err)

    def test_absolute_cd_into_an_unrecorded_repo_denies_for_missing_verdict(self):
        self.assert_deny(self.bash(f'cd "{self.repo.as_posix()}" && gh pr create --fill',
                                   cwd=self.parent), MISSING)

    def test_absolute_cd_after_an_unknown_cd_is_known_again(self):
        self.record()
        cmd = f'cd "$X"; cd "{self.repo.as_posix()}"; gh pr create --fill'
        err = self.assert_allow(self.bash(cmd, cwd=self.parent))
        self.assertNotIn("not in a git repo", err)

    def test_absolute_cd_after_an_unknown_cd_gates_that_repo(self):
        fresh = self.make_repo("e2e/fresh")  # no record
        cmd = f'cd "$X"; cd "{fresh.as_posix()}"; gh pr create --fill'
        reason = self.assert_deny(self.bash(cmd, cwd=self.parent), MISSING)
        self.assertNotIn(UNKNOWN, reason.lower())

    def test_relative_cd_from_a_non_repo_parent_is_tracked(self):
        # Control from the report: a literal relative cd already worked.
        self.assert_deny(self.bash("cd repo && gh pr create --fill", cwd=self.parent), MISSING)
