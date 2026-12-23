"""install.wire_pr_qa_gate_hook wires the pre-PR QA gate (`pr_qa_gate.py`).

Contract (plan TA4 / D10): a synchronous PreToolUse hook, in its own group,
scoped by the anchored matcher ``^(Bash|PowerShell|mcp__.*__create_pull_request)$``,
with ``onFailure: "block"`` and ``timeout: 10``, no ``async`` key and no ``if``.
Wiring is idempotent and coexists with the check-file guard, which overlaps it
on ``Bash`` and ``PowerShell``.

Every test runs against a temporary config dir; the real ~/.claude is never
touched.
"""
import contextlib
import importlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent

MATCHER = "^(Bash|PowerShell|mcp__.*__create_pull_request)$"
CHECK_FILE_MATCHER = "Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell"
SCRIPT = "pr_qa_gate.py"
CHECK_FILE_SCRIPT = "check_file_guard.py"


class WirePrQaGateHookTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT))
        self.install = importlib.import_module("install")
        # Venv-agnostic: the resolver must treat the running interpreter as a
        # base Python so `command == sys.executable` holds (see
        # tests/test_install_hooks.py::_pin_not_a_venv).
        p = mock.patch.object(sys, "base_prefix", sys.prefix)
        p.start()
        self.addCleanup(p.stop)
        self.out = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.out))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Path(tmp.name)

    # --- helpers ---
    def _settings(self) -> Path:
        return self.cfg / "settings.json"

    def _script(self, name: str = SCRIPT) -> str:
        return str(self.cfg / "hooks" / name)

    def _seed_script(self, name: str = SCRIPT) -> None:
        hooks = self.cfg / "hooks"
        hooks.mkdir(parents=True, exist_ok=True)
        (hooks / name).write_text("# stub\n", encoding="utf-8")

    def _groups(self) -> list:
        data = json.loads(self._settings().read_text(encoding="utf-8"))
        return data["hooks"]["PreToolUse"]

    def _wire(self, dry_run: bool = False) -> None:
        self.install.wire_pr_qa_gate_hook(self.cfg, dry_run=dry_run)

    def _reset_out(self) -> None:
        self.out.truncate(0)
        self.out.seek(0)

    # --- shape ---
    def test_fresh_wiring_writes_one_group_with_matcher_and_options(self):
        self._seed_script()
        self._wire()

        groups = self._groups()
        self.assertEqual(len(groups), 1)
        self.assertEqual(list(groups[0]), ["matcher", "hooks"])
        self.assertEqual(groups[0]["matcher"], MATCHER)
        self.assertEqual(len(groups[0]["hooks"]), 1)
        entry = groups[0]["hooks"][0]
        self.assertEqual(entry["type"], "command")
        self.assertEqual(entry["command"], sys.executable)
        self.assertEqual(entry["args"], [self._script()])
        self.assertEqual(entry["onFailure"], "block")
        self.assertEqual(entry["timeout"], 10)

    def test_entry_is_synchronous_and_has_no_if_rule(self):
        # The gate must be synchronous to be able to deny; an async hook's
        # decision is ignored. `if` is deliberately not used (see docstring).
        self._seed_script()
        self._wire()
        entry = self._groups()[0]["hooks"][0]
        self.assertNotIn("async", entry)
        self.assertNotIn("if", entry)

    def test_matcher_selects_shell_tools_and_mcp_create_pr_only(self):
        # Claude Code evaluates a matcher containing `^`, `(`, `.` or `*` as an
        # unanchored regex against the tool name, so `re.search` is the faithful
        # model; the anchors are what stop `BashOutput` from matching.
        self._seed_script()
        self._wire()
        pattern = re.compile(self._groups()[0]["matcher"])
        for tool in ("Bash", "PowerShell",
                     "mcp__github__create_pull_request",
                     "mcp__plugin_gh_github__create_pull_request"):
            with self.subTest(tool=tool):
                self.assertIsNotNone(pattern.search(tool))
        for tool in ("BashOutput", "xBash", "PowerShellX", "Edit", "Write", "Agent",
                     "mcp__github__list_pull_requests",
                     "mcp__github__create_pull_request_review",
                     "create_pull_request"):
            with self.subTest(tool=tool):
                self.assertIsNone(pattern.search(tool))

    # --- idempotence ---
    def test_rerun_is_a_byte_identical_noop(self):
        self._seed_script()
        self._wire()
        first = self._settings().read_text(encoding="utf-8")
        self._reset_out()
        self._wire()

        self.assertEqual(self._settings().read_text(encoding="utf-8"), first)
        self.assertEqual(len(self._groups()), 1)
        self.assertIn("already wired", self.out.getvalue())

    def test_dry_run_on_fresh_config_writes_nothing(self):
        self._seed_script()
        self._wire(dry_run=True)
        self.assertFalse(self._settings().exists())

    def test_missing_script_is_not_wired(self):
        # Never wire a hook to a script the hooks/ symlink failed to create.
        self._wire()
        if self._settings().exists():
            self.assertEqual(self._groups(), [])

    def test_drifted_options_are_rewired_in_place(self):
        self._seed_script()
        stale = {"type": "command", "command": sys.executable,
                 "args": [self._script()], "timeout": 60}
        self._settings().write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": MATCHER, "hooks": [stale]}]}}), encoding="utf-8")

        self._wire()

        groups = self._groups()
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["hooks"]), 1)
        entry = groups[0]["hooks"][0]
        self.assertEqual(entry["onFailure"], "block")
        self.assertEqual(entry["timeout"], 10)

    def test_drifted_matcher_is_rescoped_without_duplicating(self):
        self._seed_script()
        entry = {"type": "command", "command": sys.executable,
                 "args": [self._script()], "onFailure": "block", "timeout": 10}
        self._settings().write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [entry]}]}}), encoding="utf-8")

        self._wire()

        groups = self._groups()
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["matcher"], MATCHER)
        self.assertEqual(len(groups[0]["hooks"]), 1)

    def test_unrelated_settings_keys_survive(self):
        self._seed_script()
        self._settings().write_text(json.dumps(
            {"_comment_x": "keep me", "model": "opus", "hooks": {}}), encoding="utf-8")
        self._wire()
        data = json.loads(self._settings().read_text(encoding="utf-8"))
        self.assertEqual(data["_comment_x"], "keep me")
        self.assertEqual(data["model"], "opus")
        self.assertEqual(len(data["hooks"]["PreToolUse"]), 1)

    # --- coexistence with the check-file guard ---
    def _wire_both(self, gate_first: bool) -> None:
        self._seed_script()
        self._seed_script(CHECK_FILE_SCRIPT)
        if gate_first:
            self._wire()
            self.install.wire_check_file_guard_hook(self.cfg, dry_run=False)
        else:
            self.install.wire_check_file_guard_hook(self.cfg, dry_run=False)
            self._wire()

    def _assert_two_separate_groups(self) -> None:
        groups = self._groups()
        self.assertEqual(len(groups), 2)
        by_matcher = {g["matcher"]: g["hooks"] for g in groups}
        self.assertEqual(set(by_matcher), {CHECK_FILE_MATCHER, MATCHER})
        self.assertEqual([e["args"] for e in by_matcher[CHECK_FILE_MATCHER]],
                         [[self._script(CHECK_FILE_SCRIPT)]])
        self.assertEqual([e["args"] for e in by_matcher[MATCHER]],
                         [[self._script()]])

    def test_coexists_with_check_file_guard_in_separate_groups(self):
        for gate_first in (True, False):
            with self.subTest(gate_first=gate_first):
                if self._settings().exists():
                    self._settings().unlink()
                self._wire_both(gate_first)
                self._assert_two_separate_groups()

    def test_wiring_the_gate_leaves_the_check_file_guard_untouched(self):
        self._seed_script(CHECK_FILE_SCRIPT)
        self.install.wire_check_file_guard_hook(self.cfg, dry_run=False)
        before = [g for g in self._groups() if g.get("matcher") == CHECK_FILE_MATCHER]
        self._seed_script()
        self._wire()
        after = [g for g in self._groups() if g.get("matcher") == CHECK_FILE_MATCHER]
        self.assertEqual(after, before)

    def test_coexistence_is_idempotent(self):
        self._wire_both(gate_first=False)
        first = self._settings().read_text(encoding="utf-8")
        self.install.wire_check_file_guard_hook(self.cfg, dry_run=False)
        self._wire()
        self._wire()
        self.install.wire_check_file_guard_hook(self.cfg, dry_run=False)
        self.assertEqual(self._settings().read_text(encoding="utf-8"), first)
        self._assert_two_separate_groups()


class InstallCallsTheGateTest(unittest.TestCase):
    """install.py wires the gate wherever it wires the check-file guard (the
    fresh-install and the adopt/relink paths), so no install path ships the
    other PreToolUse guards without it."""

    def test_gate_is_wired_on_every_path_that_wires_the_check_file_guard(self):
        src = (ROOT / "install.py").read_text(encoding="utf-8")

        def calls(name: str) -> int:
            return len(re.findall(rf"^\s+{name}\(CLAUDE_DIR, dry_run=dry_run\)",
                                  src, re.MULTILINE))

        self.assertGreaterEqual(calls("wire_check_file_guard_hook"), 1)
        self.assertEqual(calls("wire_pr_qa_gate_hook"),
                         calls("wire_check_file_guard_hook"))


if __name__ == "__main__":
    unittest.main()
