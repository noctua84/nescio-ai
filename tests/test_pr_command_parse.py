"""Tests for hooks/pr_command_parse.py — the pure parsing layer of the pre-PR QA gate.

Covers the plan's TA2 task: the parse-relevant rows of the TA3 matrix as pure
fixtures, the never-raising ``is_candidate`` prefilter, prefilter negatives, and
``find_override``. Only ``--body-file`` touches the filesystem; a temp dir stands
in for the repo. No git is needed.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hooks import pr_command_parse as pcp  # noqa: E402


def _bash(command: object, cwd: str | None = None) -> dict:
    ev = {"tool_name": "Bash", "tool_input": {"command": command}}
    if cwd is not None:
        ev["cwd"] = cwd
    return ev


def _ps(command: object, cwd: str | None = None) -> dict:
    ev = _bash(command, cwd)
    ev["tool_name"] = "PowerShell"
    return ev


def _mcp(tool_input: object, cwd: str | None = None,
         name: str = "mcp__github__create_pull_request") -> dict:
    ev = {"tool_name": name, "tool_input": tool_input}
    if cwd is not None:
        ev["cwd"] = cwd
    return ev


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p))


class _TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.other = self.root / "other repo"
        self.other.mkdir()
        (self.root / "sub").mkdir()

    def assertSamePath(self, actual: str, expected) -> None:
        self.assertEqual(_norm(actual), _norm(str(expected)))

    def one(self, event: dict) -> pcp.PrRequest:
        reqs = pcp.parse(event)
        self.assertEqual(len(reqs), 1, reqs)
        return reqs[0]


# --- is_candidate -------------------------------------------------------------

class IsCandidateNeverRaisesTest(unittest.TestCase):
    def test_odd_events_return_false(self):
        cases = [
            None, 42, "gh pr create", [], {},
            {"tool_name": None},
            {"tool_name": 7, "tool_input": {"command": "gh pr create"}},
            {"tool_name": "Bash"},
            {"tool_name": "Bash", "tool_input": None},
            {"tool_name": "Bash", "tool_input": "gh pr create"},
            {"tool_name": "Bash", "tool_input": ["gh pr create"]},
            {"tool_name": "Bash", "tool_input": 3},
            {"tool_name": "Bash", "tool_input": {"command": None}},
            {"tool_name": "Bash", "tool_input": {"command": 123}},
            {"tool_name": "Bash", "tool_input": {"command": ["gh", "pr", "create"]}},
            {"tool_name": "PowerShell", "tool_input": {"command": b"gh pr create"}},
        ]
        for ev in cases:
            with self.subTest(event=ev):
                self.assertIs(pcp.is_candidate(ev), False)


class IsCandidatePositivesTest(unittest.TestCase):
    def test_shell_pr_creations_are_candidates(self):
        for cmd in [
            "gh pr create",
            "gh pr create --fill --draft",
            "git push -u origin HEAD && gh pr create --title t --body b",
            "cd ~/github/x && gh pr create",
            "gh.exe pr create",
            "GH PR CREATE",
            "C:\\tools\\gh.exe pr create",
            "/usr/local/bin/gh pr create",
            "gh api repos/o/r/pulls -f head=x -f base=main",
            "gh api -X POST repos/o/r/pulls",
            "gh pr new --fill",
            "gh -R o/r pr create",
            "gh --repo o/r pr new",
            "gh --repo=o/r pr create",
            '"gh" pr create',
            "if gh pr create; then echo ok; fi",
            'bash -c "gh pr create"',
            "sh -c 'gh pr create --fill'",
            "echo x | xargs gh pr create",
            "timeout -s KILL 30 gh pr create",
        ]:
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(_bash(cmd)))
                self.assertTrue(pcp.is_candidate(_ps(cmd)))

    def test_mcp_create_pull_request_tools_are_candidates(self):
        for name in ["mcp__github__create_pull_request",
                     "mcp__plugin_github_github__create_pull_request"]:
            with self.subTest(name=name):
                self.assertTrue(pcp.is_candidate({"tool_name": name, "tool_input": {}}))
                # tool_input shape is irrelevant for the MCP prefilter.
                self.assertTrue(pcp.is_candidate({"tool_name": name}))


class IsCandidateNegativesTest(unittest.TestCase):
    def test_prefilter_negatives(self):
        for cmd in [
            "gh pr view 12",
            "gh pr list",
            "gh pr merge 12 --squash",
            "gh pr checks 12",
            "cd ~/github/x && ls",
            "git log --grep pr",
            "ls -la",
            "gh api repos/o/r/issues -f title=t",
            "gh -R o/r pr view 12",
            "gh pr newest",
            "",
        ]:
            with self.subTest(cmd=cmd):
                self.assertFalse(pcp.is_candidate(_bash(cmd)))
                self.assertFalse(pcp.is_candidate(_ps(cmd)))

    def test_shell_command_from_non_shell_tool_is_not_candidate(self):
        for name in ["Write", "Edit", "Agent", "mcp__github__list_pull_requests",
                     "mcp__github__create_pull_request_review", "create_pull_request"]:
            with self.subTest(name=name):
                ev = {"tool_name": name, "tool_input": {"command": "gh pr create"}}
                self.assertFalse(pcp.is_candidate(ev))


# --- parse: mentions and non-creations ----------------------------------------

class ParseNoCreationTest(_TempDirCase):
    def test_mentions_only_return_empty(self):
        # TA3 rows 1, 2, 36, 37, 38.
        for cmd in [
            'grep -r "gh pr create" docs/',
            'git commit -m "run gh pr create later"',
            "echo gh pr create",
            "gh pr view 12",
            "gh pr create --help",
            "gh pr create -h",
            "gh pr create --title t --help",
            "cd ~/github/x && ls",
            "ls -la",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pcp.parse(_bash(cmd, str(self.root))), [])

    def test_non_shell_tool_or_missing_command_returns_empty(self):
        cwd = str(self.root)
        self.assertEqual(pcp.parse({"tool_name": "Write", "cwd": cwd,
                                    "tool_input": {"command": "gh pr create"}}), [])
        self.assertEqual(pcp.parse({"tool_name": "Bash", "cwd": cwd, "tool_input": {}}), [])
        self.assertEqual(pcp.parse(_bash(123, cwd)), [])

    def test_unbalanced_quotes_without_pr_create_do_not_raise(self):
        self.assertEqual(pcp.parse(_bash('echo "hi', str(self.root))), [])
        self.assertEqual(pcp.parse(_bash('gh pr view "12', str(self.root))), [])


# --- parse: gh pr create ------------------------------------------------------

class GhPrCreateTest(_TempDirCase):
    def test_bare_create_uses_event_cwd_and_defaults(self):
        req = self.one(_bash("gh pr create --fill", str(self.root)))
        self.assertEqual(req.kind, "gh_pr_create")
        self.assertSamePath(req.cwd, self.root)
        self.assertIsNone(req.head)
        self.assertIsNone(req.base)
        self.assertIsNone(req.body_file_text)
        self.assertIs(req.draft, False)

    def test_missing_event_cwd_falls_back_to_process_cwd(self):
        req = self.one(_bash("gh pr create"))
        self.assertSamePath(req.cwd, os.getcwd())

    def test_head_and_base_in_every_flag_form(self):
        for flags in [
            "--head feat-b --base feat-a",
            "--head=feat-b --base=feat-a",
            "-H feat-b -B feat-a",
            "-Hfeat-b -Bfeat-a",
            "--head owner:feat-b --base feat-a",
            "--head=owner:feat-b -B feat-a",
        ]:
            with self.subTest(flags=flags):
                req = self.one(_bash(f"gh pr create {flags} --title t", str(self.root)))
                self.assertEqual(req.head, "feat-b")
                self.assertEqual(req.base, "feat-a")

    def test_draft_flag(self):
        # TA3 row 22.
        for cmd, expected in [
            ("gh pr create --draft", True),
            ("gh pr create -d --title t", True),
            ("gh pr create --draft=false", False),
            ("gh pr create --title t", False),
        ]:
            with self.subTest(cmd=cmd):
                self.assertIs(self.one(_bash(cmd, str(self.root))).draft, expected)

    def test_flag_values_are_never_read_as_flags(self):
        req = self.one(_bash('gh pr create --title -d --body "--head=evil" -B main',
                             str(self.root)))
        self.assertIs(req.draft, False)
        self.assertIsNone(req.head)
        self.assertEqual(req.base, "main")

    def test_repo_flag_before_subcommand(self):
        req = self.one(_bash("gh -R o/r pr create --head x", str(self.root)))
        self.assertEqual(req.head, "x")

    def test_env_prefix_and_wrappers_are_skipped(self):
        for cmd in ["GH_TOKEN=abc gh pr create --head x",
                    "env GH_TOKEN=abc gh pr create --head x",
                    "sudo -E gh pr create --head x"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).head, "x")

    def test_chained_after_push(self):
        req = self.one(_bash("git push -u origin HEAD && gh pr create --base main",
                             str(self.root)))
        self.assertEqual(req.base, "main")

    def test_two_creations_give_two_requests(self):
        reqs = pcp.parse(_bash("gh pr create --head a; gh pr create --head b",
                               str(self.root)))
        self.assertEqual([r.head for r in reqs], ["a", "b"])

    def test_pr_request_is_frozen_with_documented_defaults(self):
        req = pcp.PrRequest(kind="gh_pr_create", cwd="/x")
        self.assertEqual((req.head, req.base, req.body_file_text, req.draft),
                         (None, None, None, False))
        with self.assertRaises(Exception):
            req.head = "y"  # type: ignore[misc]


class ShellSyntaxAndBackstopTest(_TempDirCase):
    def kinds(self, cmd: str) -> list[str]:
        return [r.kind for r in pcp.parse(_bash(cmd, str(self.root)))]

    def test_pr_new_is_an_alias_of_pr_create(self):
        req = self.one(_bash("gh pr new --head x --base main --draft", str(self.root)))
        self.assertEqual((req.kind, req.head, req.base, req.draft),
                         ("gh_pr_create", "x", "main", True))
        self.assertEqual(pcp.parse(_bash("gh pr new --help", str(self.root))), [])

    def test_shell_keywords_before_the_command_word(self):
        for cmd in ["if gh pr create --head x; then echo ok; fi",
                    "while ! gh pr create --head x; do sleep 1; done",
                    "true && { gh pr create --head x; }",
                    "if true; then\n  gh pr create --head x\nfi",
                    "! gh pr create --head x",
                    "time gh pr create --head x"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).head, "x")

    def test_wrapper_flag_values_are_skipped(self):
        for cmd in ["nice -n 5 gh pr create --head x",
                    "env -u FOO gh pr create --head x",
                    "timeout 30 gh pr create --head x",
                    "timeout -s KILL 30 gh pr create --head x",
                    "sudo -u root gh pr create --head x"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).head, "x")

    def test_unreadable_shapes_become_unparsed(self):
        for cmd in ["retry 3 gh pr create --fill",
                    "xargs gh pr create",
                    "echo x | xargs gh pr new --fill",
                    'bash -c "gh pr create --fill"',
                    "sh -c 'cd sub && gh pr create'",
                    "strace -f /usr/bin/gh -R o/r pr create",
                    "weirdwrap C:\\tools\\gh.exe pr create",
                    "time -f %e gh pr create"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.kinds(cmd), ["unparsed"])

    def test_unparsed_request_carries_tracked_cwd(self):
        reqs = pcp.parse(_bash("cd sub && xargs gh pr create", str(self.root)))
        self.assertSamePath(reqs[0].cwd, self.root / "sub")

    def test_text_that_only_mentions_the_command_is_not_a_pr(self):
        for cmd in ['git commit -m "gh pr create later"',
                    'grep -rn gh pr create docs/',
                    "echo gh pr create",
                    "ls # gh pr create",
                    'bash -c "echo hi"',
                    "xargs echo hi",
                    "gh -R o/r pr view 12"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.kinds(cmd), [])


class BodyFileTest(_TempDirCase):
    BODY = "Summary\n\nQA-Override: user said ship it without review\n"

    def test_body_file_read_relative_to_event_cwd(self):
        # TA3 row 20.
        (self.root / "body.md").write_text(self.BODY, encoding="utf-8")
        for flag in ["--body-file body.md", "-F body.md", "--body-file=body.md",
                     "-Fbody.md"]:
            with self.subTest(flag=flag):
                req = self.one(_bash(f"gh pr create --title t {flag}", str(self.root)))
                self.assertEqual(req.body_file_text, self.BODY)
                self.assertEqual(pcp.find_override(req.body_file_text),
                                 "user said ship it without review")

    def test_body_file_read_relative_to_tracked_cwd(self):
        (self.root / "sub" / "body.md").write_text("from sub", encoding="utf-8")
        (self.root / "body.md").write_text("from root", encoding="utf-8")
        req = self.one(_bash("cd sub && gh pr create -F body.md", str(self.root)))
        self.assertEqual(req.body_file_text, "from sub")
        req = self.one(_ps("Set-Location sub; gh pr create --body-file body.md",
                           str(self.root)))
        self.assertEqual(req.body_file_text, "from sub")

    def test_absolute_body_file(self):
        p = self.other / "pr body.md"
        p.write_text("abs body", encoding="utf-8")
        req = self.one(_bash(f'gh pr create -F "{p.as_posix()}"', str(self.root)))
        self.assertEqual(req.body_file_text, "abs body")

    def test_body_file_is_read_as_utf8_with_replacement(self):
        (self.root / "body.md").write_bytes("caf\u00e9 \u2014 ok\n".encode("utf-8") + b"\xff\n")
        text = self.one(_bash("gh pr create -F body.md", str(self.root))).body_file_text
        self.assertTrue(text.startswith("caf\u00e9 \u2014 ok\n"), text)
        self.assertIn("\ufffd", text)

    @unittest.skipUnless(os.name == "nt", "Git Bash path forms only matter on Windows")
    def test_git_bash_tmp_and_drive_paths_on_windows(self):
        with tempfile.TemporaryDirectory(dir=tempfile.gettempdir()) as d:
            name = Path(d).name
            (Path(d) / "b.md").write_text("tmp body", encoding="utf-8")
            posix_tmp = "/tmp/" + name + "/b.md"
            self.assertEqual(
                self.one(_bash(f"gh pr create -F {posix_tmp}", str(self.root))).body_file_text,
                "tmp body")
            drive = Path(d).drive[0].lower()
            via_drive = f"/{drive}/" + Path(d).as_posix().split(":/", 1)[1] + "/b.md"
            self.assertEqual(
                self.one(_bash(f"gh pr create -F {via_drive}", str(self.root))).body_file_text,
                "tmp body")

    @unittest.skipUnless(os.name == "nt", "Git Bash path forms only matter on Windows")
    def test_missing_git_bash_tmp_file_is_unreadable_not_c_tmp(self):
        req = self.one(_bash("gh pr create -F /tmp/definitely-not-here-4821/b.md",
                             str(self.root)))
        self.assertIsNone(req.body_file_text)

    def test_stdin_or_unreadable_body_file_leaves_no_text(self):
        for flag in ["-F -", "--body-file missing.md", "--body-file sub"]:
            with self.subTest(flag=flag):
                req = self.one(_bash(f"gh pr create {flag}", str(self.root)))
                self.assertIsNone(req.body_file_text)


class CwdTrackingBashTest(_TempDirCase):
    def test_cd_to_absolute_other_repo(self):
        # TA3 row 9.
        cmd = f'cd "{self.other.as_posix()}" && gh pr create'
        self.assertSamePath(self.one(_bash(cmd, str(self.root))).cwd, self.other)

    def test_cd_and_pushd_relative(self):
        for cmd in ["cd sub && gh pr create", "pushd sub && gh pr create",
                    "cd sub; gh pr create", "cd ./sub/../sub\ngh pr create"]:
            with self.subTest(cmd=cmd):
                self.assertSamePath(self.one(_bash(cmd, str(self.root))).cwd,
                                    self.root / "sub")

    def test_successive_cds_compose(self):
        (self.root / "sub" / "deeper").mkdir()
        req = self.one(_bash("cd sub && cd deeper && gh pr create", str(self.root)))
        self.assertSamePath(req.cwd, self.root / "sub" / "deeper")

    def test_cd_home(self):
        home = self.root / "home"
        (home / "github" / "x").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            req = self.one(_bash("cd ~/github/x && gh pr create", str(self.root)))
        self.assertSamePath(req.cwd, home / "github" / "x")

    def test_cd_into_a_missing_directory_keeps_the_previous_cwd(self):
        for cmd in ["cd nope; gh pr create",
                    "cd sub; cd nope; gh pr create",
                    f'cd "{self.root.as_posix()}/nope"; gh pr create',
                    "cd sub/body.md; gh pr create"]:
            (self.root / "sub" / "body.md").write_text("x", encoding="utf-8")
            with self.subTest(cmd=cmd):
                expected = self.root / "sub" if cmd.startswith("cd sub;") else self.root
                self.assertSamePath(self.one(_bash(cmd, str(self.root))).cwd, expected)

    @unittest.skipUnless(os.name == "nt", "MSYS drive paths exist only on Windows")
    def test_msys_drive_path(self):
        # Git Bash spells C:\Windows as /c/Windows; on Windows it must resolve there.
        req = self.one(_bash("cd /c/Windows && gh pr create", str(self.root)))
        self.assertSamePath(req.cwd, "C:/Windows")

    def test_bare_cd_makes_the_cwd_unknown(self):
        req = self.one(_bash("cd sub && cd && gh pr create", str(self.root)))
        self.assertEqual(req.cwd, pcp.UNKNOWN_CWD)

    def test_unknowable_cd_targets_make_the_cwd_unknown(self):
        for cmd in ["cd sub && cd - && gh pr create",
                    'cd sub && cd "$REPO" && gh pr create',
                    "cd $HOME && gh pr create"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).cwd,
                                 pcp.UNKNOWN_CWD)

    def test_cwd_applies_to_each_request(self):
        reqs = pcp.parse(_bash(
            "gh pr create --head a && cd sub && gh pr create --head b", str(self.root)))
        self.assertEqual(len(reqs), 2)
        self.assertSamePath(reqs[0].cwd, self.root)
        self.assertSamePath(reqs[1].cwd, self.root / "sub")


class CwdTrackingPowerShellTest(_TempDirCase):
    def test_set_location_then_gh_exe(self):
        # TA3 row 10.
        cmd = f"Set-Location '{self.other}'; gh.exe pr create"
        req = self.one(_ps(cmd, str(self.root)))
        self.assertEqual(req.kind, "gh_pr_create")
        self.assertSamePath(req.cwd, self.other)

    def test_every_powershell_cd_form(self):
        for cmd in ["cd sub; gh pr create",
                    "Set-Location sub; gh pr create",
                    "set-location sub; gh pr create",
                    "sl sub; gh pr create",
                    "pushd sub; gh pr create",
                    "Push-Location sub; gh pr create",
                    "chdir sub; gh pr create",
                    "Set-Location -Path sub; gh pr create",
                    "Set-Location -LiteralPath sub; gh pr create",
                    "Set-Location -Path .\\sub; gh pr create"]:
            with self.subTest(cmd=cmd):
                self.assertSamePath(self.one(_ps(cmd, str(self.root))).cwd,
                                    self.root / "sub")

    def test_backslash_absolute_path(self):
        cmd = f'cd "{self.other}"; gh pr create --head x'
        req = self.one(_ps(cmd, str(self.root)))
        self.assertSamePath(req.cwd, self.other)
        self.assertEqual(req.head, "x")

    def test_call_operator_on_quoted_gh_exe_path(self):
        cmd = "& 'C:\\Program Files\\GitHub CLI\\gh.exe' pr create --base main"
        self.assertEqual(self.one(_ps(cmd, str(self.root))).base, "main")

    def test_here_string_body_with_apostrophe(self):
        cmd = ("$body = @'\nWe don't need \"this\n'@\n"
               "gh pr create --head x --body $body")
        req = self.one(_ps(cmd, str(self.root)))
        self.assertEqual(req.head, "x")


# --- parse: bodies that break naive shell splitting ---------------------------

class AwkwardBodyTest(_TempDirCase):
    def test_heredoc_body_with_override(self):
        # TA3 row 21.
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\nSummary\n\n"
               "QA-Override: user said ship it now please\nEOF\n)\"")
        req = self.one(_bash(cmd, str(self.root)))
        self.assertEqual(req.kind, "gh_pr_create")
        self.assertEqual(pcp.find_override(cmd), "user said ship it now please")

    def test_heredoc_body_with_odd_double_quote(self):
        # TA3 row 32.
        cmd = ("gh pr create --head feat-x --body \"$(cat <<'EOF'\nHe said \"hi\n"
               "EOF\n)\"")
        req = self.one(_bash(cmd, str(self.root)))
        self.assertEqual(req.head, "feat-x")
        self.assertIsNone(pcp.find_override(cmd))
        with_override = cmd.replace("He said", "QA-Override: user approved the skip\nHe said")
        self.one(_bash(with_override, str(self.root)))
        self.assertEqual(pcp.find_override(with_override), "user approved the skip")

    def test_markdown_table_in_body_keeps_head(self):
        # TA3 row 33.
        for cmd in [
            'gh pr create --head feat-x --body "| a | b |\n|---|---|\n| 1 | 2 |"',
            "gh pr create --head feat-x --body \"$(cat <<'EOF'\n| a | b |\n|---|---|\nEOF\n)\"",
            "gh pr create --head feat-x --body-file - <<'EOF'\n| a | b |\nEOF",
            "gh pr create --body \"$(cat <<EOF\n| a | b |\nEOF\n)\" --head feat-x",
        ]:
            with self.subTest(cmd=cmd):
                reqs = pcp.parse(_bash(cmd, str(self.root)))
                self.assertEqual([r.head for r in reqs], ["feat-x"])

    def test_backticks_in_body(self):
        # TA3 row 34.
        for cmd in [
            "gh pr create --head feat-x --body 'Use `code` here'",
            "gh pr create --head feat-x --body \"$(cat <<'EOF'\nUse `code` here\nEOF\n)\"",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).head, "feat-x")

    def test_apostrophe_in_quoted_heredoc(self):
        # TA3 row 35.
        for cmd in [
            "gh pr create --head feat-x --body \"$(cat <<'EOF'\nWe don't break\nEOF\n)\"",
            "gh pr create --head feat-x --body-file - <<'EOF'\nWe don't break\nEOF",
            "gh pr create --head feat-x --body-file - <<-EOF\n\tWe don't break\n\tEOF",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).head, "feat-x")

    def test_command_after_heredoc_is_still_parsed(self):
        cmd = ("cat > body.md <<'EOF'\nit's here\nEOF\n"
               "cd sub && gh pr create --head y")
        req = self.one(_bash(cmd, str(self.root)))
        self.assertEqual(req.head, "y")
        self.assertSamePath(req.cwd, self.root / "sub")


class ParseErrorTest(_TempDirCase):
    def test_unbalanced_quotes_with_pr_create_raise(self):
        # TA3 row 27 (D5).
        for event in [
            _bash('gh pr create --title "oops', str(self.root)),
            _bash("git push && gh pr create --body 'it's broken'", str(self.root)),
            _bash('gh.exe pr create --title "x', str(self.root)),
            _ps('gh pr create --title "oops', str(self.root)),
        ]:
            with self.subTest(cmd=event["tool_input"]["command"]):
                with self.assertRaises(pcp.ParseError):
                    pcp.parse(event)

    def test_parse_error_is_an_exception_subclass(self):
        self.assertTrue(issubclass(pcp.ParseError, Exception))


# --- parse: gh api ------------------------------------------------------------

class GhApiTest(_TempDirCase):
    def test_post_by_fields(self):
        # TA3 row 24.
        req = self.one(_bash("gh api repos/o/r/pulls -f head=x -f base=main -f title=t",
                             str(self.root)))
        self.assertEqual(req.kind, "gh_api")
        self.assertSamePath(req.cwd, self.root)
        self.assertEqual((req.head, req.base, req.draft), ("x", "main", False))
        self.assertIsNone(req.body_file_text)

    def test_post_forms(self):
        for cmd in [
            "gh api -X POST repos/o/r/pulls",
            "gh api --method POST /repos/o/r/pulls",
            "gh api --method=post repos/o/r/pulls",
            "gh api repos/o/r/pulls/ -F head=x",
            "gh api repos/o/r/pulls --field head=x",
            "gh api repos/o/r/pulls --raw-field head=x",
            "gh api repos/o/r/pulls --input pr.json",
            "gh api 'repos/{owner}/{repo}/pulls' -f head=x",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.one(_bash(cmd, str(self.root))).kind, "gh_api")

    def test_head_owner_prefix_and_draft_field(self):
        req = self.one(_bash("gh api repos/o/r/pulls -f head=me:feat -F draft=true",
                             str(self.root)))
        self.assertEqual(req.head, "feat")
        self.assertIs(req.draft, True)

    def test_get_and_non_pulls_endpoints_return_empty(self):
        # TA3 row 25.
        for cmd in [
            "gh api repos/o/r/pulls",
            "gh api repos/o/r/pulls --jq '.[].number'",
            "gh api repos/o/r/pulls -H 'Accept: application/vnd.github+json'",
            "gh api -X GET repos/o/r/pulls -f state=open",
            "gh api repos/o/r/pulls/12 -f title=t",
            "gh api repos/o/r/pulls/12/comments -f body=x",
            "gh api repos/o/r/issues -f title=t",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(pcp.parse(_bash(cmd, str(self.root))), [])

    def test_api_after_cd_uses_tracked_cwd(self):
        req = self.one(_bash("cd sub && gh api repos/o/r/pulls -f head=x", str(self.root)))
        self.assertSamePath(req.cwd, self.root / "sub")


# --- parse: MCP ---------------------------------------------------------------

class McpTest(_TempDirCase):
    def test_mcp_fields(self):
        # TA3 row 26.
        body = "Summary\nQA-Override: user said ship it without review\n"
        req = self.one(_mcp({"owner": "o", "repo": "r", "head": "me:feat", "base": "main",
                             "title": "t", "body": body, "draft": True}, str(self.root)))
        self.assertEqual(req.kind, "mcp")
        self.assertSamePath(req.cwd, self.root)
        self.assertEqual((req.head, req.base, req.draft), ("feat", "main", True))
        self.assertEqual(req.body_file_text, body)
        self.assertEqual(pcp.find_override(req.body_file_text),
                         "user said ship it without review")

    def test_mcp_missing_fields(self):
        req = self.one(_mcp({}, str(self.root),
                            name="mcp__plugin_github_github__create_pull_request"))
        self.assertEqual(req.kind, "mcp")
        self.assertEqual((req.head, req.base, req.body_file_text, req.draft),
                         (None, None, None, False))

    def test_mcp_draft_must_be_true(self):
        req = self.one(_mcp({"head": "x", "draft": "false"}, str(self.root)))
        self.assertIs(req.draft, False)


# --- find_override ------------------------------------------------------------

class LineContinuationTest(_TempDirCase):
    CONTINUED = [
        "gh \\\n  pr create --fill",
        "gh \\\r\n  pr create --fill",
        "gh pr \\\n  create --fill",
        "gh -R o/r \\\n pr create --fill",
        "g\\\nh pr create --fill",
        "cd sub && gh \\\n pr create --head x",
    ]

    def test_continued_commands_are_candidates_and_parse(self):
        for cmd in self.CONTINUED:
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(_bash(cmd)))
                reqs = pcp.parse(_bash(cmd, str(self.root)))
                self.assertEqual([r.kind for r in reqs], ["gh_pr_create"])

    def test_continued_gh_api_is_a_candidate_and_parses(self):
        cmd = "gh api \\\n  repos/o/r/pulls -X POST \\\n -f head=x -f base=main"
        self.assertTrue(pcp.is_candidate(_bash(cmd)))
        req = self.one(_bash(cmd, str(self.root)))
        self.assertEqual((req.kind, req.head, req.base), ("gh_api", "x", "main"))

    def test_powershell_backtick_newline(self):
        for cmd in ["gh `\n  pr create --fill", "gh `\r\n  pr create --fill"]:
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(_ps(cmd)))
                self.assertEqual(self.one(_ps(cmd, str(self.root))).kind, "gh_pr_create")

    def test_single_quoted_backslash_newline_is_literal(self):
        # Inside single quotes the backslash is text: this is an echo, not a PR.
        cmd = "echo 'gh \\\n pr create'"
        self.assertEqual(pcp.parse(_bash(cmd, str(self.root))), [])

    def test_continuation_does_not_hide_an_unbalanced_quote(self):
        with self.assertRaises(pcp.ParseError):
            pcp.parse(_bash("gh \\\n pr create --title 'oops", str(self.root)))


class SubshellCwdScopeTest(_TempDirCase):
    def cwd_of(self, cmd: str):
        return self.one(_bash(cmd, str(self.root))).cwd

    def test_cd_in_a_subshell_does_not_leak(self):
        for cmd in ["(cd sub) ; gh pr create",
                    "(cd sub); gh pr create",
                    "(cd sub && true) && gh pr create",
                    "(cd sub\n)\ngh pr create",
                    f'(cd "{self.other.as_posix()}"); gh pr create']:
            with self.subTest(cmd=cmd):
                self.assertSamePath(self.cwd_of(cmd), self.root)

    def test_command_substitution_does_not_leak(self):
        for cmd in ["x=$(cd sub; pwd); gh pr create",
                    "echo $(cd sub && pwd) && gh pr create",
                    "x=`cd sub; pwd`; gh pr create"]:
            with self.subTest(cmd=cmd):
                self.assertSamePath(self.cwd_of(cmd), self.root)

    def test_cd_inside_the_subshell_still_applies_there(self):
        self.assertSamePath(self.cwd_of("(cd sub && gh pr create)"), self.root / "sub")
        self.assertSamePath(self.cwd_of("echo $(cd sub; gh pr create)"), self.root / "sub")

    def test_cd_before_and_after_the_subshell_compose(self):
        req = self.one(_bash("cd sub; (cd .. ); gh pr create", str(self.root)))
        self.assertSamePath(req.cwd, self.root / "sub")

    def test_nested_subshells_restore_each_level(self):
        (self.root / "sub" / "deeper").mkdir()
        cmd = "cd sub; (cd deeper; (cd ..); gh pr create --head a); gh pr create --head b"
        reqs = pcp.parse(_bash(cmd, str(self.root)))
        self.assertSamePath(reqs[0].cwd, self.root / "sub" / "deeper")
        self.assertSamePath(reqs[1].cwd, self.root / "sub")

    def test_parens_inside_quotes_are_not_scopes(self):
        cmd = "cd sub && echo '(' && gh pr create --title 'a ) b'"
        self.assertSamePath(self.cwd_of(cmd), self.root / "sub")

    def test_stray_close_paren_does_not_raise(self):
        cmd = "case x in x) cd sub;; esac; gh pr create"
        self.assertEqual([r.kind for r in pcp.parse(_bash(cmd, str(self.root)))],
                         ["gh_pr_create"])

    def test_forged_marker_text_is_inert(self):
        cmd = "cd sub; \x01SCOPE_CLOSE; gh pr create"
        self.assertSamePath(self.cwd_of(cmd), self.root / "sub")


def _body_of(command: str) -> str | None:
    """The parsed ``--body`` value of the one PR request in ``command``."""
    return pcp.parse(_bash(command, "/x"))[0].body_text


class FindOverrideTest(unittest.TestCase):
    def test_absent(self):
        for text in [None, "", "gh pr create --body 'no override here'",
                     "qa-override: lowercase is not the marker"]:
            with self.subTest(text=text):
                self.assertIsNone(pcp.find_override(text))

    def test_plain_line(self):
        self.assertEqual(pcp.find_override("QA-Override: the user approved skipping"),
                         "the user approved skipping")

    def test_double_quoted_body(self):
        # TA3 row 17: trailing quote characters are stripped.
        cmd = "gh pr create --body \"QA-Override: user said 'ship it without review'\""
        self.assertEqual(pcp.find_override(_body_of(cmd)),
                         "user said 'ship it without review")
        self.assertIsNone(pcp.find_override(cmd))  # the raw line is not read

    def test_single_quoted_body(self):
        cmd = "gh pr create --title t --body 'QA-Override: user approved the skip'"
        self.assertEqual(pcp.find_override(_body_of(cmd)), "user approved the skip")
        self.assertIsNone(pcp.find_override(cmd))

    def test_heredoc_body(self):
        cmd = ("gh pr create --body \"$(cat <<'EOF'\n## Summary\n\n"
               "QA-Override: user said ship it, reviewed by hand\n\nEOF\n)\"")
        self.assertEqual(pcp.find_override(cmd), "user said ship it, reviewed by hand")

    def test_trailing_paren_and_eof(self):
        for text, expected in [
            ("QA-Override: user wants it shipped EOF", "user wants it shipped"),
            ("QA-Override: user wants it shipped\nEOF\n)\"", "user wants it shipped"),
            ("QA-Override: user wants it shipped EOF)\"", "user wants it shipped"),
            ("QA-Override: user wants it shipped  \t", "user wants it shipped"),
            ("QA-Override: user wants it shipped\r\nmore", "user wants it shipped"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(pcp.find_override(text), expected)

    def test_eof_inside_a_word_is_kept(self):
        self.assertEqual(pcp.find_override("QA-Override: handled the HEREOF"),
                         "handled the HEREOF")

    def test_short_and_empty_reasons_are_returned(self):
        self.assertEqual(pcp.find_override("QA-Override: ok"), "ok")
        self.assertEqual(pcp.find_override("QA-Override:\nnext line"), "")
        self.assertEqual(pcp.find_override("QA-Override:   \"\n"), "")

    def test_no_space_after_colon_and_tab(self):
        self.assertEqual(pcp.find_override("QA-Override:\tuser approved"), "user approved")
        self.assertEqual(pcp.find_override("QA-Override:user approved"), "user approved")

    def test_prose_mentions_are_not_overrides(self):
        for text in [
            "The gate denies unless the body has `QA-Override: <reason>` (15+ chars, logged).",
            "`QA-Override: user said ship it without review`",
            "Add a line QA-Override: user said ship it without review to bypass.",
            "- QA-Override: user said ship it without review",
            "gh pr create --body 'Use `QA-Override: <reason>` (15+ chars)'",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(pcp.find_override(text))

    def test_fenced_blocks_are_documentation(self):
        for fence in ["```", "~~~", "````"]:
            text = f"Intro\n{fence}\nQA-Override: user said ship it without review\n{fence}\n"
            with self.subTest(fence=fence):
                self.assertIsNone(pcp.find_override(text))
        text = "```\nQA-Override: inside fence\n```\nQA-Override: real reason after it\n"
        self.assertEqual(pcp.find_override(text), "real reason after it")
        # A shorter or different fence does not close the block.
        self.assertIsNone(pcp.find_override("````\n```\nQA-Override: still fenced\n````"))

    def test_indented_line_start_counts(self):
        self.assertEqual(pcp.find_override("Summary\n  QA-Override: user approved the skip"),
                         "user approved the skip")

    def test_first_override_wins(self):
        text = "QA-Override: first reason given\nQA-Override: second reason given"
        self.assertEqual(pcp.find_override(text), "first reason given")


if __name__ == "__main__":
    unittest.main()
