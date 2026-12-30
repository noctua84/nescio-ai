"""Mutation twins for the UI auditor charter pins (``test_ui_auditor_charter``).

Each test applies one edit to the loaded charter or orchestrator text, in memory
only, and shows that the pin it targets then fails. The real text must pass the
same pin first, so a twin cannot go green by testing a pin that never held.
"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
from test_post_build_qa_charters import _section  # noqa: E402
from test_ui_auditor_charter import (  # noqa: E402
    STEP2A_HEADING,
    _assert_cleanup_on_every_exit,
    _assert_kill_gated_on_identity,
    _assert_never_kills_by_name_or_port,
    _assert_pgid_reads_trimmed,
    _assert_pid_identity_recorded,
    _assert_posix_start,
    _assert_readiness_stop_gated,
    _assert_recovery_gated_on_identity,
    _assert_recovery_reads_its_own_run,
    _assert_shell_var_only_in_start_block,
    _assert_start_group_checked_after_readiness,
    _assert_windows_start_detached,
    _drop_bullet,
    _read,
)


class _Bites:
    def _assert_bites(self, check, original: str, mutated: str) -> None:
        self.assertNotEqual(original, mutated, "mutation did not change the text")
        check(self, original)  # sanity: the real text passes
        with self.assertRaises(AssertionError):
            check(self, mutated)


class PidIdentityBiteTest(_Bites, unittest.TestCase):
    """The server.pid identity, kill-gate and recovery pins fail when their rule goes."""

    @classmethod
    def setUpClass(cls):
        cls.lifecycle = _section(_read("ui-auditor"), "## Process Lifecycle", "## ")
        step2a = _section(_section(_read("orchestrator"), "## PHASE 5: VERIFY", "## "),
                          STEP2A_HEADING, "### ")
        cls.recovery = next((" ".join(p.split()) for p in re.split(r"\n\s*\n", step2a)
                             if "server.pid" in p), "")


    def test_dropping_the_verify_rule_fails_the_kill_gate(self):
        self._assert_bites(_assert_kill_gated_on_identity, self.lifecycle,
                           _drop_bullet(self.lifecycle, "Verify before any kill."))

    def test_ungating_a_stop_fails_the_kill_gate(self):
        self._assert_bites(_assert_kill_gated_on_identity, self.lifecycle,
                           self.lifecycle.replace("After the identity check, ", "", 1))

    def test_a_bare_pid_record_fails_the_identity_pin(self):
        self._assert_bites(_assert_pid_identity_recorded, self.lifecycle,
                           self.lifecycle.replace("<pid>|<start time>|<process name>",
                                                  "<pid>"))

    def test_a_posix_process_name_fails_the_identity_pin(self):
        self._assert_bites(_assert_pid_identity_recorded, self.lifecycle,
                           self.lifecycle.replace(
                               "`<pid>|<start time>` (`ps -o lstart=`",
                               "`<pid>|<start time>|<process name>` (`ps -o lstart=,comm=`", 1))

    def test_dropping_the_posix_group_id_fails_the_identity_pin(self):
        self._assert_bites(_assert_pid_identity_recorded, self.lifecycle,
                           self.lifecycle.replace(" plus a group ID equal to the PID", "", 1))

    def test_recording_the_command_line_fails_the_identity_pin(self):
        self._assert_bites(_assert_pid_identity_recorded, self.lifecycle,
                           self.lifecycle.replace(r"\$_.Name", r"\$_.Name,\$_.CommandLine", 1))
        self._assert_bites(_assert_pid_identity_recorded, self.lifecycle,
                           self.lifecycle.replace("ps -o lstart=", "ps -o lstart=,args=", 1))

    def test_ungating_the_readiness_stop_fails_the_readiness_exception_pin(self):
        no_lstart = re.sub(r"\s+only if `ps -o lstart= -p <pid>` still matches `server\.pid`,"
                           r" else kill nothing", "", self.lifecycle, count=1)
        by_pgid = self.lifecycle.replace("only if `ps -o lstart= -p <pid>`",
                                         "only if `ps -o pgid= -p <pid> | tr -d ' '`", 1)
        for name, mutated in (("dropped", no_lstart), ("pgid, not lstart", by_pgid)):
            with self.subTest(mutation=name):
                self._assert_bites(_assert_readiness_stop_gated, self.lifecycle, mutated)

    def test_escalating_the_readiness_stop_fails_the_readiness_exception_pin(self):
        ready = "if not, `kill -TERM <pid>` and return"
        escalated = self.lifecycle.replace(
            ready, "if not, `kill -TERM <pid>`, then `kill -KILL <pid>`, and return", 1)
        grouped = self.lifecycle.replace(ready, "if not, `kill -TERM -- -<pid>` and return", 1)
        unstated = self.lifecycle.replace("(no group, no `-KILL`)", "(no group)", 1)
        for name, mutated in (("-KILL added", escalated), ("group kill", grouped),
                              ("no -KILL unstated", unstated)):
            with self.subTest(mutation=name):
                self._assert_bites(_assert_readiness_stop_gated, self.lifecycle, mutated)

    def test_dropping_the_exception_pointer_fails_the_readiness_exception_pin(self):
        self._assert_bites(_assert_readiness_stop_gated, self.lifecycle, self.lifecycle.replace(
            " (the readiness check below is the one exception)", "", 1))

    def test_dropping_the_posix_group_recheck_fails_the_kill_gate(self):
        dropped = re.sub(r"; elsewhere `ps -o pgid= -p <pid> \| tr -d ' '`"
                         r"\s+must also still\s+equal\s+the PID", "", self.lifecycle, count=1)
        untrimmed = self.lifecycle.replace("-p <pid> | tr -d ' '`", "-p <pid>`", 1)
        for name, mutated in (("dropped", dropped), ("untrimmed", untrimmed)):
            with self.subTest(mutation=name):
                self._assert_bites(_assert_kill_gated_on_identity, self.lifecycle, mutated)

    def test_dropping_the_recovery_identity_check_fails_the_recovery_gate(self):
        mutated = re.sub(r"kill only if[^;]*;", "", self.recovery)
        self._assert_bites(_assert_recovery_gated_on_identity, self.recovery, mutated)

    def test_dropping_the_recovery_posix_group_check_fails_the_recovery_gate(self):
        dropped = re.sub(r"; on POSIX, the same start time[^.]*\.", ".", self.recovery, count=1)
        by_name = self.recovery.replace(
            "process group ID equal to the PID (`ps -o lstart=,pgid=`)",
            "name (`ps -o lstart=,comm=`)", 1)
        for name, mutated in (("dropped", dropped), ("by_name", by_name)):
            with self.subTest(mutation=name):
                self._assert_bites(_assert_recovery_gated_on_identity, self.recovery, mutated)

    def test_dropping_the_recovery_pgid_trim_fails_the_recovery_gate(self):
        self._assert_bites(_assert_recovery_gated_on_identity, self.recovery,
                           self.recovery.replace(", with the group ID's padding trimmed", "", 1))

    def test_dropping_the_recovery_kill_escalation_fails_the_recovery_gate(self):
        self._assert_bites(_assert_recovery_gated_on_identity, self.recovery,
                           self.recovery.replace(
                               ", then `kill -KILL -- -<pid>` if it survives", "", 1))

    def test_reading_any_run_fails_the_own_run_pin(self):
        self._assert_bites(_assert_recovery_reads_its_own_run, self.recovery,
                           self.recovery.replace(", never an older run", "", 1))


class LifecycleRulesBiteTest(_Bites, unittest.TestCase):
    """The lifecycle pins the reviewer found missing fail when their rule goes.

    Each mutation is applied to the loaded charter text in memory only.
    """

    @classmethod
    def setUpClass(cls):
        cls.lifecycle = _section(_read("ui-auditor"), "## Process Lifecycle", "## ")

    def test_dropping_the_stdout_detach_fails_the_windows_start_pin(self):
        mutated = "".join(
            ln.replace(" >/dev/null 2>&1", "") if "Start-Process" in ln else ln
            for ln in self.lifecycle.splitlines(keepends=True))
        self._assert_bites(_assert_windows_start_detached, self.lifecycle, mutated)

    def test_dropping_never_by_port_owner_fails_the_kill_pin(self):
        self._assert_bites(_assert_never_kills_by_name_or_port, self.lifecycle,
                           self.lifecycle.replace(" and never by port owner", "", 1))

    def test_dropping_the_every_exit_path_rule_fails_the_cleanup_pin(self):
        mutated = "".join(ln for ln in self.lifecycle.splitlines(keepends=True)
                          if "every exit path" not in ln)
        self._assert_bites(_assert_cleanup_on_every_exit, self.lifecycle, mutated)

    def test_dropping_the_macos_fallback_fails_the_posix_start_pin(self):
        self._assert_bites(_assert_posix_start, self.lifecycle,
                           self.lifecycle.replace(" || set -m", "", 1))

    def test_recording_outside_the_start_call_fails_the_posix_start_pin(self):
        self._assert_bites(_assert_posix_start, self.lifecycle,
                           self.lifecycle.replace(
                               'P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid"',
                               "P=$!", 1))

    # The post-readiness group check, with its lead-in, as written in the charter.
    READY_CHECK = re.compile(r" Once it\s+answers, elsewhere, (check `\[[^;]*;\s+if not,"
                             r" `kill -TERM <pid>` and return `BLOCKED`\.)")

    def test_dropping_the_start_group_check_fails_the_posix_start_pin(self):
        mutated = self.READY_CHECK.sub("", self.lifecycle, count=1)
        for check in (_assert_posix_start, _assert_start_group_checked_after_readiness):
            with self.subTest(check=check.__name__):
                self._assert_bites(check, self.lifecycle, mutated)

    def test_moving_the_group_check_into_the_start_bullet_fails_the_readiness_pin(self):
        m = self.READY_CHECK.search(self.lifecycle)
        self.assertIsNotNone(m, "no post-readiness group check to move")
        moved = self.lifecycle.replace(m.group(0), "", 1).replace(
            "`ps` pads it.", "`ps` pads it. Then " + m.group(1), 1)
        for check in (_assert_posix_start, _assert_start_group_checked_after_readiness):
            with self.subTest(check=check.__name__):
                self._assert_bites(check, self.lifecycle, moved)

    def test_moving_the_group_check_before_readiness_fails_the_readiness_pin(self):
        m = self.READY_CHECK.search(self.lifecycle)
        self.assertIsNotNone(m, "no post-readiness group check to move")
        early = self.lifecycle.replace(m.group(0), "", 1).replace(
            "- **Wait for readiness.**", "- **Check the group.** " + m.group(1)
            + "\n- **Wait for readiness.**", 1)
        self._assert_bites(_assert_start_group_checked_after_readiness, self.lifecycle, early)

    def test_stripping_any_pgid_trim_fails_the_trim_pin(self):
        text = _read("ui-auditor")
        trims = list(re.finditer(r"ps -o pgid= -p \S+( \| tr -d ' ')", text))
        self.assertGreaterEqual(len(trims), 2, "expected the verify and readiness pgid reads")
        for m in trims:
            with self.subTest(at=m.start()):
                mutated = text[:m.start(1)] + text[m.end(1):]
                self._assert_bites(_assert_pgid_reads_trimmed, text, mutated)

    def test_an_untrimmed_read_in_the_trim_sentence_fails_the_trim_pin(self):
        text = _read("ui-auditor")
        self._assert_bites(_assert_pgid_reads_trimmed, text, text.replace(
            "whitespace-trimmed: `ps` pads it.",
            "whitespace-trimmed: `ps` pads it (`ps -o pgid= -p <pid>`).", 1))

    def test_shell_var_p_appears_only_in_the_start_block(self):
        _assert_shell_var_only_in_start_block(self, _read("ui-auditor"))

    def test_reading_p_in_the_readiness_check_fails_the_start_block_pin(self):
        text = _read("ui-auditor")
        m = self.READY_CHECK.search(text)
        self.assertIsNotNone(m, "no post-readiness group check to mutate")
        for name, old, var in (("ps read", "-p <pid> |", "$P"), ("compare", '= "<pid>"', "$P"),
                               ("kill", "kill -TERM <pid>", "$P"),
                               ("brace form", "-p <pid> |", "${P}")):
            with self.subTest(mutation=name):
                vacuous = m.group(1).replace(old, old.replace("<pid>", var), 1)
                self._assert_bites(_assert_shell_var_only_in_start_block, text,
                                   text.replace(m.group(1), vacuous, 1))

    def test_unquoting_the_windows_start_path_fails_the_windows_start_pin(self):
        self._assert_bites(_assert_windows_start_detached, self.lifecycle,
                           self.lifecycle.replace(r"""'\"$W\start.cmd\"'""",
                                                  r"'$W\start.cmd'", 1))


if __name__ == "__main__":
    unittest.main()
