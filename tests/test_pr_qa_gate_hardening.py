"""End-to-end coverage for the PR QA gate fix wave (hooks/pr_qa_gate.py).

Every case goes event in -> ``main()`` -> hook JSON out, against the real git repo
built by _pr_qa_gate_fixture.py (``feature`` one source commit past ``origin/main``).
It covers the reviewer findings of docs/reports/2026-12-24-0121-post-build-qa-gate.md:
shell keywords, wrappers, ``gh pr new`` / ``-R``, the unparsed backstop, line
continuations, subshell cwd scoping, ``cd`` into a missing directory, Windows Git
Bash body-file paths, override placement, git errors versus "not a repository",
and base refs (``origin/x``, ``refs/...``, shas) in the gate and the recorder.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

from _pr_qa_gate_fixture import OVERRIDE, ROOT, SCRIPT, GateRepoCase, gate, git, qstore  # noqa: E402

RECORDER = ROOT / "scripts" / "record_qa_verdict.py"
REASON = "user said ship it without review"
DUBIOUS = ("fatal: detected dubious ownership in repository at '/x'\n"
           "To add an exception for this directory, call:\n\n"
           "\tgit config --global --add safe.directory /x")
NOT_A_REPO = "fatal: not a git repository (or any of the parent directories): .git"
GERMAN_NOT_A_REPO = ("fatal: Kein Git-Repository (oder irgendeines der "
                     "Elternverzeichnisse): .git")


class _MainCase(GateRepoCase):
    """Drives ``gate.main()`` in-process with the event on stdin."""

    def main_run(self, event: dict) -> tuple[int, dict | None, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(event))), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate.main()
        text = out.getvalue().strip()
        decision = json.loads(text)["hookSpecificOutput"] if text else None
        return code, decision, err.getvalue()

    def main_deny(self, event: dict, *needles: str) -> str:
        code, decision, err = self.main_run(event)
        self.assertEqual(code, 0, f"deny must exit 0; stderr: {err}")
        self.assertIsNotNone(decision, f"expected a deny JSON, got allow; stderr: {err}")
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        reason = decision["permissionDecisionReason"]
        for needle in needles:
            self.assertIn(needle.lower(), reason.lower())
        return reason

    def main_allow(self, event: dict) -> str:
        code, decision, err = self.main_run(event)
        self.assertEqual(code, 0, f"allow must exit 0; stderr: {err}")
        self.assertIsNone(decision, f"expected allow, got {decision}")
        return err


# --- shell shapes --------------------------------------------------------------
# Each of these really runs `gh pr create|new` in the event cwd.
PARSED_SHAPES = [
    "gh pr new --fill",
    "sudo -E gh pr new --fill",
    "sudo -u root -E gh pr create --fill",
    "if gh pr create --fill; then :; fi",
    "if true; then gh pr create --fill; fi",
    "if false; then :; else gh pr new --fill; fi",
    "! gh pr create --fill",
    "{ gh pr create --fill; }",
    "for i in 1; do gh pr create --fill; done",
    "until gh pr create --fill; do sleep 1; done",
    "nice -n 5 gh pr create --fill",
    "env -u FOO gh pr create --fill",
    "timeout 60 gh pr create --fill",
    "timeout -s KILL 60 gh pr new --fill",
    "GH_DEBUG=1 gh pr new --fill",
    "command gh pr create --fill",
    "gh -R o/r pr create --fill",
    "gh --repo o/r pr new --fill",
    '"gh" pr create --fill',
    '"/c/Program Files/GitHub CLI/gh.exe" pr create --fill',
    "gh \\\n  pr create --fill",
    "gh pr \\\r\n  new --fill",
    "sudo -E \\\n  gh pr new --fill",
    "g\\\nh pr create --fill",
]
# Shapes the parser cannot read structurally: the backstop must still gate them.
BACKSTOP_SHAPES = [
    "xargs gh pr create",
    "echo x | xargs gh pr new --fill",
    "bash -c 'gh pr create --fill'",
    'sh -c "gh -R o/r pr new --fill"',
    "strace -f gh pr create --fill",
]
POWERSHELL_SHAPES = [
    "gh `\n  pr create --fill",
    "gh `\r\n  pr new --fill",
    '& "C:\\Program Files\\GitHub CLI\\gh.exe" pr create --fill',
    "gh -R o/r pr new --fill",
]
# Commands that merely mention a PR creation: never a false deny.
MENTIONS = [
    'echo "gh pr new --fill"',
    "grep -rn 'gh pr create' hooks",
    'git commit -m "docs: explain gh pr new"',
    "printf '%s\\n' 'sudo gh pr create'",
]


class ShellShapeTest(_MainCase):
    """Finding 1: keywords, wrappers, `gh pr new` and `-R` reach the verdict check."""

    def test_parsed_shapes_without_record_deny(self):
        for cmd in PARSED_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd), "missing verdict")

    def test_parsed_shapes_with_head_record_allow(self):
        self.record()
        for cmd in PARSED_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd))

    def test_backstop_shapes_without_record_deny(self):
        for cmd in BACKSTOP_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd), "missing verdict")

    def test_backstop_shapes_with_head_record_allow(self):
        self.record()
        for cmd in BACKSTOP_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd))

    def test_powershell_shapes_without_record_deny(self):
        for cmd in POWERSHELL_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd, tool="PowerShell"), "missing verdict")

    def test_powershell_shapes_with_head_record_allow(self):
        self.record()
        for cmd in POWERSHELL_SHAPES:
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd, tool="PowerShell"))

    def test_mentions_are_never_denied(self):
        for cmd in MENTIONS:
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd))
        self.assertEqual(self.override_lines(), [])

    def test_hook_script_from_stdin_denies_sudo_and_keyword_shapes(self):
        # The real process boundary: stdin JSON in, deny JSON on stdout, exit 0.
        for cmd in ("sudo -E gh pr new --fill", "if ! gh pr create --fill; then :; fi"):
            with self.subTest(cmd=cmd):
                proc = subprocess.run([sys.executable, str(SCRIPT)],
                                      input=json.dumps(self.bash(cmd)).encode("utf-8"),
                                      capture_output=True, timeout=60, check=False)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                out = json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertIn("missing verdict", out["permissionDecisionReason"])


# --- cwd tracking --------------------------------------------------------------
class CwdTrackingTest(_MainCase):
    """Finding 2 (missing `cd` target) and the subshell cwd leak."""

    def setUp(self):
        super().setUp()
        self.other = self.make_repo("other")  # same history, no record
        self.o = self.other.as_posix()

    def test_cd_into_missing_dir_then_semicolon_gates_the_original_repo(self):
        for cmd in ("cd zz_missing; gh pr create --fill",
                    "cd zz_missing/deeper ; gh pr new --fill",
                    "pushd zz_missing; gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd), "missing verdict")

    def test_cd_into_missing_dir_with_head_record_allows_as_the_repo(self):
        self.record()
        err = self.main_allow(self.bash("cd zz_missing; gh pr create --fill"))
        self.assertNotIn("not in a git repo", err)

    def test_cd_into_missing_dir_then_and_and_never_raises(self):
        # gh never runs after a failed `cd ... &&`, so allow and deny are both
        # acceptable; the hook must still answer cleanly.
        for cmd in ("cd zz_missing && gh pr create --fill",
                    "cd zz_missing && cd .. && gh pr new --fill"):
            with self.subTest(cmd=cmd):
                code, decision, err = self.main_run(self.bash(cmd))
                self.assertEqual(code, 0, err)
                if decision is not None:
                    self.assertEqual(decision["permissionDecision"], "deny")

    def test_powershell_set_location_into_missing_dir_keeps_the_repo(self):
        for cmd in ("Set-Location zz_missing; gh pr create --fill",
                    "Set-Location -Path zz_missing; gh pr new --fill"):
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd, tool="PowerShell"), "missing verdict")

    def test_tracked_cd_into_an_unrecorded_repo_denies(self):
        self.record()  # control: the cwd really is tracked into `other`
        self.main_deny(self.bash(f'cd "{self.o}"; gh pr create --fill'), "missing verdict")

    def test_subshell_cd_does_not_leak_into_the_recorded_repo(self):
        self.record()
        for cmd in (f'(cd "{self.o}"); gh pr create --fill',
                    f'( (cd src) ; cd "{self.o}" ) ; gh pr create --fill',
                    f'( (cd "{self.o}") ; (cd src) ) && gh pr new --fill',
                    f'x=`cd "{self.o}"; pwd`; gh pr create --fill',
                    f'x=$(cd "{self.o}" && pwd); gh pr create --fill'):
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd))

    def test_subshell_cd_does_not_borrow_another_repos_record(self):
        # The fail-open direction: the other repo is recorded, this one is not.
        self.record(repo=self.other)
        for cmd in (f'(cd "{self.o}"); gh pr create --fill',
                    f'( (cd src) ; cd "{self.o}" ) ; gh pr create --fill',
                    f'x=`cd "{self.o}"`; gh pr new --fill'):
            with self.subTest(cmd=cmd):
                self.main_deny(self.bash(cmd), "missing verdict")

    def test_gh_inside_the_subshell_uses_the_subshell_cwd(self):
        self.record()
        self.main_deny(self.bash(f'( (cd src) ; cd "{self.o}" ; gh pr create --fill )'),
                       "missing verdict")
        self.record(repo=self.other)
        self.main_allow(self.bash(f'( (cd src) ; cd "{self.o}" ; gh pr create --fill )'))

    def test_every_pr_in_one_command_must_pass(self):
        self.record()
        cmd = f'gh pr create --fill; (cd "{self.o}" && gh pr new --fill)'
        self.main_deny(self.bash(cmd), "missing verdict")


# --- override placement ----------------------------------------------------------
class OverridePlacementTest(_MainCase):
    """Finding 4: an override is a line-start or --body/-b value, never prose."""

    def body_file(self, text: str) -> str:
        (self.repo / "body.md").write_text(text, encoding="utf-8", newline="\n")
        return "gh pr create --title t --body-file body.md"

    def assert_no_override(self, cmd: str) -> None:
        reason = self.main_deny(self.bash(cmd), "missing verdict")
        self.assertNotIn("too short", reason)
        self.assertEqual(self.override_lines(), [])

    def test_override_outside_the_body_does_not_count(self):
        for cmd in (f'gh pr create --title "QA-Override: {REASON}" --body b',
                    f'gh pr create -t "QA-Override: {REASON}" -b b',
                    f'git commit -m "QA-Override: {REASON}" && gh pr create --fill',
                    f'echo "QA-Override: {REASON}"; gh pr create --fill'):
            with self.subTest(cmd=cmd):
                self.assert_no_override(cmd)

    def test_override_mentioned_mid_body_or_in_backticks_does_not_count(self):
        for body in (f"See QA-Override: {REASON} in the docs",
                     f"Use `QA-Override: {REASON}` only when asked"):
            with self.subTest(body=body):
                self.assert_no_override(f'gh pr create --title t --body "{body}"')

    def test_override_as_body_value_counts_in_every_spelling(self):
        for cmd in (f'gh pr create --title t -b "QA-Override: {REASON}"',
                    f'gh pr create --title t --body="QA-Override: {REASON}"',
                    f"gh pr create --title t --body 'QA-Override: {REASON}'",
                    f"gh pr create --title t --body \"$(echo 'QA-Override: {REASON}')\""):
            with self.subTest(cmd=cmd):
                self.main_allow(self.bash(cmd))
        self.assertEqual(len(self.override_lines()), 4)

    def test_tilde_fence_of_four_is_not_closed_by_three(self):
        cmd = self.body_file(f"Intro\n\n~~~~\n~~~\nQA-Override: {REASON}\n~~~\n")
        self.assert_no_override(cmd)

    def test_override_after_the_real_closing_fence_counts(self):
        cmd = self.body_file(f"~~~~\n~~~\nQA-Override: example\n~~~~\n\n{OVERRIDE}\n")
        self.main_allow(self.bash(cmd))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("ship it without review", lines[0]["reason"])

    def test_backtick_fence_is_not_closed_by_a_tilde_fence(self):
        cmd = self.body_file(f"```\n~~~\nQA-Override: {REASON}\n~~~\n")
        self.assert_no_override(cmd)

    def test_override_inside_an_indented_code_block_does_not_count(self):
        # Four leading spaces after a blank line is a Markdown code block: the body
        # shows the syntax, it does not invoke it (same rule as a fenced block).
        cmd = self.body_file(f"How to bypass the gate:\n\n    QA-Override: {REASON}\n\nDone.\n")
        self.assert_no_override(cmd)

    def test_override_inside_a_fenced_heredoc_does_not_count(self):
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               f"## Syntax\n\n```\nQA-Override: {REASON}\n```\nEOF\n)\"")
        self.assert_no_override(cmd)

    def test_placeholder_reason_in_a_heredoc_is_no_override(self):
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               "QA-Override: <reason> goes here when the user asks\nEOF\n)\"")
        self.assert_no_override(cmd)

    def test_backstop_request_honours_a_body_override_and_logs_its_kind(self):
        cmd = ("xargs gh pr create --body \"$(cat <<'EOF'\n"
               f"QA-Override: {REASON}\nEOF\n)\"")
        self.main_allow(self.bash(cmd))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["kind"], "unparsed")
        self.assertIn(REASON, lines[0]["reason"])

    def test_backstop_request_does_not_read_an_inline_body_override(self):
        # The backstop does not parse flags, so an inline --body is not read at all.
        self.assert_no_override(f'xargs gh pr create --body "QA-Override: {REASON}"')


# --- Windows Git Bash body-file paths --------------------------------------------
def _msys(path) -> str:
    p = path.as_posix() if hasattr(path, "as_posix") else str(path).replace("\\", "/")
    return f"/{p[0].lower()}{p[2:]}"


@unittest.skipUnless(os.name == "nt", "Git Bash path spellings only apply on Windows")
class WindowsBodyFilePathTest(_MainCase):
    """Finding 3: `/tmp/...` and `/c/...` body files are read where gh reads them."""

    def test_git_bash_tmp_body_file_override_allows_and_logs(self):
        name = f"prqa-{uuid.uuid4().hex[:12]}"
        real = os.path.join(tempfile.gettempdir(), name)
        os.makedirs(real)
        self.addCleanup(shutil.rmtree, real, True)
        with open(os.path.join(real, "b.md"), "w", encoding="utf-8") as fh:
            fh.write(f"Summary\n\n{OVERRIDE}\n")
        self.main_allow(self.bash(f"gh pr create --title t --body-file /tmp/{name}/b.md"))
        self.assertEqual(len(self.override_lines()), 1)

    def test_missing_git_bash_tmp_body_file_grants_nothing(self):
        name = f"prqa-absent-{uuid.uuid4().hex[:12]}"
        self.main_deny(self.bash(f"gh pr create --title t -F /tmp/{name}/b.md"),
                       "missing verdict")
        self.assertEqual(self.override_lines(), [])

    def test_drive_prefixed_body_file_override_allows(self):
        (self.tmp / "b.md").write_text(f"{OVERRIDE}\n", encoding="utf-8")
        target = _msys(self.tmp / "b.md")  # outside the repo: only the absolute path works
        self.assertTrue(target.startswith("/"), target)
        self.main_allow(self.bash(f'gh pr create --title t -F "{target}"'))
        self.assertEqual(len(self.override_lines()), 1)

    def test_cd_to_drive_prefixed_repo_then_relative_body_file(self):
        other = self.make_repo("other")
        (other / "b.md").write_text(f"{OVERRIDE}\n", encoding="utf-8")
        self.main_allow(self.bash(f'cd "{_msys(other)}" && gh pr create -F b.md'))
        self.assertEqual(len(self.override_lines(other)), 1)
        self.assertEqual(self.override_lines(), [])

    def test_cd_to_drive_prefixed_unrecorded_repo_denies(self):
        other = self.make_repo("other")
        self.record()
        self.main_deny(self.bash(f'cd "{_msys(other)}" && gh pr create --fill'),
                       "missing verdict")


# --- git errors versus "not a repository" ----------------------------------------
class GitErrorTest(_MainCase):
    """Finding 2: only git's own "not a git repository" may let a PR through (D5)."""

    def fake_common_dir(self, code, stderr):
        real = qstore._run_git

        def run(cwd, *args, env=None):
            if "--git-common-dir" in args:
                return code, "", stderr
            return real(cwd, *args, env=env)
        return mock.patch.object(qstore, "_run_git", side_effect=run)

    def test_dubious_ownership_denies_even_with_a_head_record(self):
        self.record()
        with self.fake_common_dir(128, DUBIOUS):
            reason = self.main_deny(self.bash("gh pr create --fill"),
                                    "could not determine whether", "dubious ownership")
        self.assertIn(str(self.repo), reason)
        self.assertNotIn("\n", reason)

    def test_dubious_ownership_with_valid_override_allows_but_is_not_logged(self):
        with self.fake_common_dir(128, DUBIOUS):
            err = self.main_allow(self.bash(f'gh pr create --body "QA-Override: {REASON}"'))
        self.assertIn("not logged", err)
        self.assertIn("dubious ownership", err)
        self.assertEqual(self.override_lines(), [])

    def test_unknown_git_failure_without_message_denies(self):
        with self.fake_common_dir(134, ""):
            self.main_deny(self.bash("gh pr new --fill"), "could not determine whether",
                           "status 134")

    def test_not_a_repository_allows_with_a_note(self):
        with self.fake_common_dir(128, NOT_A_REPO):
            err = self.main_allow(self.bash("gh pr create --fill"))
        self.assertIn("not in a git repo", err)

    def test_store_lookup_forces_english_git_messages(self):
        os.environ.update({"LC_ALL": "de_DE.UTF-8", "LANG": "de_DE.UTF-8",
                           "LANGUAGE": "de", "NESCIO_SENTINEL": "kept"})
        seen: list[dict | None] = []

        def localized_git(cmd, **kw):
            env = kw.get("env")
            seen.append(env)
            english = env is not None and env.get("LC_ALL") == "C"
            return subprocess.CompletedProcess(
                cmd, 128, "", NOT_A_REPO if english else GERMAN_NOT_A_REPO)

        plain = self.tmp / "plain"
        plain.mkdir()
        with mock.patch.object(qstore.subprocess, "run", side_effect=localized_git):
            self.assertEqual(qstore.locate_store(plain), (None, None))
            err = self.main_allow(self.bash("gh pr create --fill", cwd=plain))
        self.assertIn("not in a git repo", err)
        env = seen[0]
        self.assertIsNotNone(env, "locate_store must pass an explicit environment")
        self.assertEqual((env["LC_ALL"], env["LANGUAGE"]), ("C", "C"))
        self.assertEqual(env.get("NESCIO_SENTINEL"), "kept", "the rest of the env is kept")
        self.assertIn("PATH", {k.upper() for k in env})
        self.assertEqual(os.environ["LC_ALL"], "de_DE.UTF-8", "os.environ is not mutated")

    def test_real_git_under_a_foreign_locale_still_reads_not_a_repo(self):
        os.environ.update({"LC_ALL": "de_DE.UTF-8", "LANG": "de_DE.UTF-8",
                           "LANGUAGE": "de", "GIT_CEILING_DIRECTORIES": str(self.tmp)})
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(qstore.locate_store(plain), (None, None))
        self.assertIn("not in a git repo", self.main_allow(self.bash("gh pr new", cwd=plain)))

    def test_store_lookup_failure_in_a_repo_never_reads_as_not_a_repo(self):
        with mock.patch.object(qstore.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("git", 3)):
            self.main_deny(self.bash("sudo -E gh pr new --fill"),
                           "could not determine whether", "timed out")


# --- base refs ------------------------------------------------------------------------
class BaseRefTest(_MainCase):
    """`--base` accepts a branch, origin/<branch>, a full ref or a sha."""

    def setUp(self):
        super().setUp()
        self.main_sha = self.rev("main")
        self.branch("docs-only")
        self.commit(self.repo, {"docs/guide.md": "# Guide\n"}, "docs only")

    def test_docs_only_pr_is_exempt_for_every_base_spelling(self):
        for base in ("main", "origin/main", "refs/remotes/origin/main", "refs/heads/main",
                     self.main_sha, self.main_sha[:12]):
            with self.subTest(base=base):
                self.main_allow(self.bash(f"gh pr create --base {base} --fill"))
                self.main_allow(self.bash(f"gh pr new -B {base} --fill"))

    def test_unresolvable_base_is_not_exempt(self):
        for base in ("origin/no-such", "refs/heads/no-such", "no-such"):
            with self.subTest(base=base):
                self.main_deny(self.bash(f"gh pr create --base {base} --fill"),
                               "missing verdict")

    def test_explicit_head_with_remote_qualified_base(self):
        git(self.repo, "checkout", "-q", "feature")
        self.main_allow(self.bash("gh pr create --head docs-only --base origin/main --fill"))
        self.main_deny(self.bash("gh pr create --head feature --base origin/main --fill"),
                       "missing verdict")


class RecorderToGateTest(_MainCase):
    """The recorder's --base contract, and its record unlocking the gate."""

    def report(self) -> str:
        path = self.repo / ".sisyphus" / "reviews" / "qa.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# QA report\n\n**Commit:** {self.rev()}\n"
                        f"**Tree:** {self.rev('HEAD^{tree}')}\n**Verdict:** PASS\n\n"
                        "## Findings\n\nNone.\n", encoding="utf-8", newline="\n")
        return str(path)

    def record_via_script(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(RECORDER), "--report", self.report(),
                               *args], cwd=self.repo, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60,
                              stdin=subprocess.DEVNULL, check=False)

    def test_recorded_with_each_base_spelling_then_the_gate_allows(self):
        for base in ("origin/main", "refs/remotes/origin/main", self.rev("main")):
            with self.subTest(base=base):
                proc = self.record_via_script("--base", base)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.main_allow(self.bash("gh pr create --fill"))

    def test_unresolvable_explicit_base_exits_2_and_the_gate_still_denies(self):
        for base in ("origin/no-such", "refs/heads/no-such", "deadbeef0000"):
            with self.subTest(base=base):
                proc = self.record_via_script("--base", base)
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertIn(f"--base {base!r}", proc.stderr)
                self.assertEqual(list(self.store().glob("*.json")), [])
                self.main_deny(self.bash("gh pr create --fill"), "missing verdict")


if __name__ == "__main__":
    unittest.main()
