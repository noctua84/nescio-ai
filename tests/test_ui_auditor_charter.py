"""Charter pins for the UI auditor and its VERIFY Step 2a wiring (plan B5).

The UI auditor starts a dev server, drives a browser and writes screenshots
outside the repo, so what is pinned here is the safety contract its prose
carries: the narrow tool set, the inputs it refuses to guess, the process
lifecycle that stops exactly the server it started, the privacy rules for
captured data, and the store it may only ever add to. The orchestrator side
pins where Step 2a sits in VERIFY and how its findings are routed.

Agent file names and names inside the prose resolve through
``test_agent_definitions._themed`` so the pins hold after ``apply_theme.py``.
Checks are scoped to the section that carries each rule and are mostly
case-insensitive, so rewording an unrelated line does not break them.
"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
from test_agent_definitions import (  # noqa: E402
    AGENTS_DIR,
    FRONTMATTER_RE,
    _themed,
    _tool_tokens,
)
from test_post_build_qa_charters import _pos, _section  # noqa: E402


def _read(functional_name: str) -> str:
    return (AGENTS_DIR / f"{_themed(functional_name)}.md").read_text(encoding="utf-8")


def _frontmatter(text: str) -> dict:
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise AssertionError("missing YAML frontmatter block")
    fields = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "#")):
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def _bullets(section: str) -> list:
    """Top-level ``- `` bullets of a section, continuation lines joined."""
    items = []
    for line in section.splitlines():
        if line.startswith("- "):
            items.append(line[2:])
        elif items and line.startswith("  ") and line.strip():
            items[-1] += " " + line.strip()
        elif not line.strip():
            continue
        elif items:
            items.append("")  # a non-bullet line ends the current bullet
    return [b for b in items if b]


def _paragraph_with(case: unittest.TestCase, text: str, needle: str) -> str:
    """The blank-line-delimited paragraph containing ``needle``, flattened."""
    for para in re.split(r"\n\s*\n", text):
        if needle in para:
            return " ".join(para.split())
    case.fail(f"no paragraph contains {needle!r}")


def _lead_bullet(section: str, lead: str) -> str:
    """The top-level bullet that opens with the bold lead ``**<lead>**``."""
    return next((b for b in _bullets(section) if b.startswith(f"**{lead}")), "")


def _drop_bullet(section: str, lead: str) -> str:
    """``section`` without the bullet opening ``- **<lead>`` (for mutation checks)."""
    out, skipping = [], False
    for line in section.splitlines(keepends=True):
        if line.startswith("- "):
            skipping = line.startswith(f"- **{lead}")
        elif skipping and line.strip() and not line.startswith("  "):
            skipping = False
        if not skipping:
            out.append(line)
    return "".join(out)


# `ps -o` fields a POSIX identity may read. `args`, `cmd` and `command` carry
# the full command line, which can hold tokens. `comm` is excluded too: setsid,
# sh and the server binary exec one another, so the name changes after start
# and a name check would never match at stop (the server would leak).
PS_IDENTITY_FIELDS = {"pid", "lstart", "pgid"}


def _assert_identity_excludes_command_line(case: unittest.TestCase, text: str) -> None:
    case.assertNotIn("CommandLine", text)
    for m in re.finditer(r"ps -o\s+([\w=,]+)", text):
        fields = {f.rstrip("=") for f in m.group(1).split(",") if f}
        case.assertLessEqual(fields, PS_IDENTITY_FIELDS, m.group(0))


def _assert_pid_identity_recorded(case: unittest.TestCase, lifecycle: str) -> None:
    """``server.pid`` holds ``<pid>|<start time>|<process name>`` on Windows and
    ``<pid>|<start time>`` plus a group ID equal to the PID on POSIX; never the
    command line, and never a POSIX process name."""
    record = _lead_bullet(lifecycle, "Record it.")
    case.assertTrue(record, "no **Record it.** bullet in Process Lifecycle")
    case.assertIn("server.pid", record)
    case.assertIn("<pid>|<start time>|<process name>", record)  # Windows shape
    case.assertRegex(record, r"(?i)never the command line")
    for field in ("_.ProcessId", "_.CreationDate", "_.Name"):  # Windows identity
        case.assertIn(field, record)
    case.assertIn("`<pid>|<start time>`", record)  # POSIX shape: no name field
    case.assertIn("ps -o lstart=", record)
    case.assertRegex(record, r"(?i)elsewhere the name is not stable")
    case.assertRegex(record, r"(?i)group id equal to the pid")
    _assert_identity_excludes_command_line(case, lifecycle)


# The POSIX start check: the started PID must lead its own group, read trimmed.
# It runs in a later Bash call than the start, so it names `<pid>`, not `$P`.
START_GROUP_CHECK = re.compile(
    r"""check `\[ "\$\(ps -o pgid= -p <pid> \| tr -d ' '\)" = "<pid>" \]`[^;]*;"""
    r"""\s+if not, `kill -TERM <pid>` and return `BLOCKED`""")


def _assert_start_group_checked_after_readiness(case: unittest.TestCase, lifecycle: str) -> None:
    """The group-ID check runs only once the URL answers: checked inside the start
    bullet it can run before ``setsid`` has made the child a group leader."""
    flat = " ".join(lifecycle.split())
    hits = list(START_GROUP_CHECK.finditer(flat))
    case.assertTrue(hits, "POSIX start does not check the group ID equals the PID")
    poll = _pos(case, flat, "Poll the URL until it answers")
    for m in hits:
        case.assertLess(poll, m.start(), "group check runs before readiness")
    start = _lead_bullet(lifecycle, "Start, elsewhere.")
    case.assertTrue(start, "no **Start, elsewhere.** bullet in Process Lifecycle")
    case.assertNotRegex(start, START_GROUP_CHECK)
    case.assertNotIn("ps -o pgid=", start)
    case.assertNotIn("kill -TERM", start)


def _assert_shell_var_only_in_start_block(case: unittest.TestCase, text: str) -> None:
    """``$P`` is set in the POSIX start call; a later Bash call does not see it,
    so any ``$P`` outside the start code block reads an empty string."""
    lead = _pos(case, text, "- **Start, elsewhere.**")
    open_at = _pos(case, text[lead:], "```bash") + lead
    close_at = _pos(case, text[open_at + 7:], "```") + open_at + 7
    case.assertIn("P=$!", text[open_at:close_at], "start block does not set $P")
    for m in re.finditer(r"\$P\b", text):
        case.assertTrue(open_at < m.start() < close_at,
                        f"$P outside the start block: {text[m.start() - 30:m.end() + 10]!r}")


def _assert_pgid_reads_trimmed(case: unittest.TestCase, text: str) -> None:
    """``ps`` pads the pgid column, so every read is piped through ``tr -d ' '``
    before it is compared. No sentence is exempt, the one that says to trim
    included."""
    flat = " ".join(text.split())
    hits = list(re.finditer(r"ps -o\s+[\w=,]*\bpgid=[^`|)]*", flat))
    case.assertTrue(hits, "no `ps -o pgid=` read in the charter")
    for m in hits:
        case.assertTrue(flat[m.end():].startswith("| tr -d ' '"),
                        f"untrimmed pgid read: {flat[m.start():m.end() + 15]!r}")


def _assert_posix_start(case: unittest.TestCase, lifecycle: str) -> None:
    """POSIX start: script file in ``$SCRATCH``, its own process group (``setsid``,
    or ``set -m`` on macOS), and ``$!`` recorded with its start time in the same
    call; the group ID is compared trimmed, and only after readiness."""
    start = _lead_bullet(lifecycle, "Start, elsewhere.")
    case.assertTrue(start, "no **Start, elsewhere.** bullet in Process Lifecycle")
    case.assertIn("`$SCRATCH/start.sh`", start)
    case.assertIn('sh "$SCRATCH/start.sh"', start)
    case.assertRegex(start, r"(?i)leader of its own process group")
    case.assertRegex(start, r"(?i)macos has no `setsid`; `set -m`")
    case.assertIn("command -v setsid >/dev/null && L=setsid || set -m", start)
    case.assertIn("</dev/null &", start)
    case.assertRegex(start, r"(?i)in one bash call")
    case.assertIn('P=$!; echo "$P|$(ps -o lstart= -p $P)" >"<run>/server.pid"', start)
    case.assertRegex(start, r"(?i)compare every pgid whitespace-trimmed: `ps` pads it")
    _assert_start_group_checked_after_readiness(case, lifecycle)


def _assert_windows_start_detached(case: unittest.TestCase, lifecycle: str) -> None:
    """The PowerShell start reads its PID from a file and detaches all three stdio
    handles: the server inherits PowerShell's stdout, so without ``>/dev/null
    2>&1`` the Bash call blocks until the server exits."""
    line = next((ln for ln in lifecycle.splitlines()
                 if "powershell" in ln.lower() and "Start-Process" in ln), "")
    case.assertTrue(line, "no PowerShell Start-Process invocation")
    case.assertRegex(line, r"\.pid'")
    # Started from a script file in $SCRATCH; the embedded double quotes keep a
    # scratch path with a space in it as one argument to cmd /c.
    case.assertIn(r"""-ArgumentList '/c','\"$W\start.cmd\"'""", line)
    case.assertTrue(line.rstrip().endswith("</dev/null >/dev/null 2>&1"), line)


def _assert_never_kills_by_name_or_port(case: unittest.TestCase, lifecycle: str) -> None:
    case.assertNotRegex(lifecycle, r"(?i)taskkill[^\n]*/IM\b")
    case.assertNotRegex(lifecycle, r"\b(pkill|killall|fuser)\b")
    flat = " ".join(lifecycle.split())
    case.assertRegex(flat, r"(?i)never by process name and never by port owner")
    case.assertRegex(flat, r"(?i)still held afterwards, report it; do not kill whatever holds it")


def _assert_cleanup_on_every_exit(case: unittest.TestCase, lifecycle: str) -> None:
    rule = next((b for b in _bullets(lifecycle) if "every exit path" in b.lower()), "")
    case.assertTrue(rule, "no lifecycle rule covers every exit path")
    lower = rule.lower()
    case.assertIn("stop the server", lower)
    case.assertIn("remove `$scratch`", lower)
    case.assertIn("`BLOCKED` included", rule)


def _assert_kill_gated_on_identity(case: unittest.TestCase, lifecycle: str) -> None:
    """A verify rule precedes every stop, and a stale PID is never killed."""
    bullets = _bullets(lifecycle)
    verify = _lead_bullet(lifecycle, "Verify before any kill.")
    case.assertTrue(verify, "no **Verify before any kill.** bullet in Process Lifecycle")
    lower = verify.lower()
    case.assertIn("server.pid", verify)
    case.assertRegex(lower, r"kill only on an exact match")
    case.assertIn("mismatch", lower)
    case.assertIn("missing process", lower)
    case.assertIn("stale", lower)
    case.assertRegex(lower, r"do not kill")
    case.assertIn("report", lower)
    case.assertRegex(lower, r"only[^.]*port is free")
    # POSIX re-check carries the group ID too, not only the start time.
    case.assertRegex(verify, r"elsewhere `ps -o pgid= -p <pid> \| tr -d ' '`"
                             r"\s+must also still\s+equal\s+the PID")
    case.assertLess(verify.find("pgid"), lower.find("kill only on an exact match"))
    for lead in ("Stop, Windows.", "Stop, elsewhere."):
        stop = _lead_bullet(lifecycle, lead)
        case.assertTrue(stop, f"no **{lead}** bullet")
        case.assertRegex(stop.lower(), r"after the identity check", lead)
        case.assertLess(bullets.index(verify), bullets.index(stop), lead)
    stop = _lead_bullet(lifecycle, "Stop, elsewhere.")
    case.assertLess(_pos(case, stop, "kill -TERM -- -<pid>"), _pos(case, stop, "kill -KILL -- -<pid>"))


def _assert_recovery_gated_on_identity(case: unittest.TestCase, para: str) -> None:
    """The orchestrator re-checks the identity before it kills a recovered PID:
    start time and name on Windows, start time and a group ID equal to the PID
    on POSIX, the group ID compared with its ``ps`` padding trimmed. It escalates
    TERM to KILL and kills nothing on a mismatch."""
    lower = para.lower()
    case.assertIn("server.pid", para)
    case.assertIn("<pid>|<start>|<name>", para)
    case.assertIn("(POSIX: `<pid>|<start>`)", para)
    win = re.search(r"kill only if[^.;]*same start time and name", lower)
    case.assertIsNotNone(win, "recovery does not gate the Windows kill on start time and name")
    posix = re.search(r"on posix, the same start time and a process group id equal to the pid"
                      r" \(`ps -o lstart=,pgid=`\)", lower)
    case.assertIsNotNone(posix, "recovery does not gate the POSIX kill on start time and group")
    # A padded pgid never equals the PID, so an untrimmed compare skips every kill.
    case.assertRegex(lower, r"\(`ps -o lstart=,pgid=`\), with the group id's padding trimmed\.",
                     "recovery does not trim the pgid before comparing it")
    for kill in ("taskkill", "kill -TERM -- -<pid>", "kill -KILL -- -<pid>"):
        at = _pos(case, para, kill)
        case.assertLess(win.start(), at, kill)
        case.assertLess(posix.start(), at, kill)
    case.assertLess(para.find("kill -TERM"), para.find("kill -KILL"))
    case.assertRegex(lower, r"on a mismatch kill nothing")
    case.assertIn("stale pid", lower)
    _assert_identity_excludes_command_line(case, para)


def _assert_recovery_reads_its_own_run(case: unittest.TestCase, para: str) -> None:
    """Recovery reads ``server.pid`` from the run this dispatch created, never an
    older run whose PID may since have been reused."""
    m = re.search(r"read `server\.pid` from the run directory under `<common-dir>/nescio-qa/ui/`"
                  r" that this dispatch's return names \(else the newest it created\),"
                  r" never an older run", para)
    case.assertIsNotNone(m, "recovery does not pin server.pid to this dispatch's run")


EXPECTED_TOOLS = {"Read", "Write", "Bash", "Grep", "Glob"}


class UiAuditorFrontmatterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fields = _frontmatter(_read("ui-auditor"))
        cls.tools = _tool_tokens(cls.fields.get("tools", ""))

    def test_tool_set_is_exactly_read_write_bash_grep_glob(self):
        self.assertEqual(self.tools, EXPECTED_TOOLS)

    def test_no_mcp_edit_or_figma_tool_is_granted(self):
        for token in self.tools:
            with self.subTest(token=token):
                self.assertFalse(token.startswith("mcp__"), token)
                self.assertNotIn("edit", token.lower())
                self.assertNotIn("figma", token.lower())
        self.assertNotIn("mcp__", self.fields.get("tools", ""))

    def test_model_and_effort(self):
        self.assertEqual(self.fields.get("model"), "claude-opus-5-5")
        self.assertEqual(self.fields.get("effort"), "medium")

    def test_name_matches_the_file(self):
        self.assertEqual(self.fields.get("name"), _themed("ui-auditor"))


class UiAuditorCharterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = _read("ui-auditor")
        cls.lower = cls.text.lower()
        cls.inputs = _section(cls.text, "## Required Inputs", "## ")
        cls.privacy = _section(cls.text, "## Privacy", "## ")
        cls.setup = _section(cls.text, "## Setup", "## ")
        cls.lifecycle = _section(cls.text, "## Process Lifecycle", "## ")
        cls.fidelity = _section(cls.text, "## Mode 2: Design Fidelity", "## ")

    # -- Required inputs ------------------------------------------------------

    def test_missing_input_returns_blocked(self):
        self.assertRegex(self.inputs, r"(?i)if any is missing[^.]*`BLOCKED`")

    def test_each_required_input_is_named(self):
        lower = self.inputs.lower()
        for term in ("dev-server command", "port", "auth", "seed", "viewport",
                     "theme", "locale", "flows", "design source"):
            with self.subTest(term=term):
                self.assertIn(term, lower)

    def test_as_is_url_only_on_localhost_or_a_stated_sandbox_else_blocked(self):
        bullet = next((b for b in _bullets(self.inputs) if "as-is" in b.lower()), "")
        self.assertTrue(bullet, "no Required Inputs bullet covers an as-is URL")
        lower = bullet.lower()
        self.assertIn("localhost", lower)
        self.assertIn("sandbox", lower)
        self.assertIn("`BLOCKED`", bullet)

    # -- Dependencies ---------------------------------------------------------

    def test_never_npm_install_in_the_product_repo(self):
        self.assertRegex(self.setup, r"(?i)never run `npm install` in the product")

    def test_every_npm_install_is_forbidden_or_scoped_to_scratch(self):
        hits = list(re.finditer(r"npm install", self.text))
        self.assertTrue(hits)
        for m in hits:
            before = self.text[max(0, m.start() - 20):m.start()].lower()
            after = self.text[m.end():m.end() + 30]
            with self.subTest(at=m.start()):
                self.assertTrue(
                    "never" in before or after.startswith(' --prefix "$SCRATCH"'),
                    f"unscoped npm install: {self.text[m.start() - 20:m.end() + 30]!r}")

    # -- Process lifecycle ----------------------------------------------------

    def test_windows_start_uses_start_process_passthru(self):
        self.assertIn("Start-Process", self.lifecycle)
        self.assertIn("-PassThru", self.lifecycle)

    def test_windows_start_writes_pid_to_a_file_with_all_stdio_detached(self):
        _assert_windows_start_detached(self, self.lifecycle)

    def test_posix_start_leads_its_own_group_with_a_macos_fallback(self):
        _assert_posix_start(self, self.lifecycle)

    def test_posix_group_check_runs_only_after_readiness(self):
        _assert_start_group_checked_after_readiness(self, self.lifecycle)

    def test_every_pgid_read_is_whitespace_trimmed(self):
        _assert_pgid_reads_trimmed(self, self.text)

    def test_server_and_scratch_are_cleaned_up_on_every_exit_path(self):
        _assert_cleanup_on_every_exit(self, self.lifecycle)

    def test_no_powershell_command_substitution_captures_the_pid(self):
        # A `$(powershell ...)` capture blocks until the server exits.
        self.assertNotRegex(self.text, r"(?i)\$\(\s*powershell")

    def test_windows_stop_is_tree_kill_by_pid_with_pathconv_disabled(self):
        self.assertIn("MSYS_NO_PATHCONV=1 taskkill /T /F /PID", self.lifecycle)

    def test_never_kills_by_process_name_or_port_owner(self):
        self.assertNotRegex(self.text, r"(?i)taskkill[^\n]*/IM\b")
        self.assertNotRegex(self.text, r"\b(pkill|killall)\b")
        _assert_never_kills_by_name_or_port(self, self.lifecycle)

    def test_pid_is_recorded_in_server_pid(self):
        self.assertIn("server.pid", self.lifecycle)

    def test_port_is_checked_before_start_and_after_stop(self):
        for section, name in ((self.setup, "Setup"), (self.lifecycle, "Lifecycle")):
            with self.subTest(section=name):
                self.assertIn("netstat", section)
                self.assertIn("lsof", section)

    def test_scratch_comes_from_mktemp_d(self):
        self.assertIn("mktemp -d", self.setup)
        self.assertIn("mktemp -d", self.text)

    def test_store_path_is_nescio_qa_ui(self):
        self.assertIn("nescio-qa/ui/", self.setup)

    # -- Privacy --------------------------------------------------------------

    def test_synthetic_seed_only(self):
        self.assertRegex(self.privacy, r"(?i)synthetic seed only")

    def test_credentials_never_stored_or_printed(self):
        self.assertRegex(self.privacy, r"(?i)credentials are never stored or printed")

    def test_urls_lose_query_string_and_fragment(self):
        self.assertRegex(self.privacy, r"(?i)strip the query string and\s+fragment")

    def test_tokens_are_redacted(self):
        self.assertIn("[REDACTED]", self.privacy)
        lower = self.privacy.lower()
        for term in ("bearer", "jwt"):
            with self.subTest(term=term):
                self.assertIn(term, lower)

    def test_links_are_store_relative_never_absolute(self):
        lower = self.privacy.lower()
        self.assertIn("store-relative", lower)
        self.assertIn("never an absolute path", lower)

    # -- Store: write-only, no pruning ----------------------------------------

    def test_carve_outs_are_write_only_and_permit_no_deletion(self):
        para = _paragraph_with(self, self.text, "carve-out")
        lower = para.lower()
        self.assertIn("write-only", lower)
        self.assertRegex(lower, r"none of them permits a deletion")
        self.assertRegex(lower, r"never delete earlier runs from the store")

    def test_no_prune_or_retention_deletion_instruction(self):
        for pattern in (r"\bprun(e|es|ed|ing)\b", r"\brm\s+-r", r"-delete\b",
                        r"older than", r"keep (only )?the (last|latest|newest)"):
            with self.subTest(pattern=pattern):
                self.assertNotRegex(self.lower, pattern)

    # -- Design fidelity ------------------------------------------------------

    def test_image_only_findings_are_labelled_approximate(self):
        bullet = next((b for b in _bullets(self.fidelity) if "approximate" in b), "")
        self.assertTrue(bullet, "no Design Fidelity rule mentions `approximate`")
        self.assertIn("image", bullet.lower())

    def test_pixel_diff_is_same_size_only_and_never_stretches(self):
        bullet = next((b for b in _bullets(self.fidelity) if "pixel diff" in b.lower()), "")
        self.assertTrue(bullet, "no Pixel diff rule")
        lower = bullet.lower()
        self.assertIn("same-size", lower)
        self.assertRegex(lower, r"never\s+stretch")

    # -- Verdict recording ----------------------------------------------------

    def test_charter_never_invokes_record_qa_verdict(self):
        self.assertNotIn("record_qa_verdict", self.text)


class OrchestratorStep2aTest(unittest.TestCase):
    HEADING = "### Step 2a: UI Audit"

    @classmethod
    def setUpClass(cls):
        cls.text = _read("orchestrator")
        cls.verify = _section(cls.text, "## PHASE 5: VERIFY", "## ")
        cls.step2a = _section(cls.verify, cls.HEADING, "### ")
        cls.flat = " ".join(cls.step2a.split())

    def test_heading_appears_once_in_verify(self):
        self.assertEqual(len(re.findall(rf"(?m)^{re.escape(self.HEADING)}", self.text)), 1)
        self.assertEqual(len(re.findall(rf"(?m)^{re.escape(self.HEADING)}", self.verify)), 1)

    def test_step2a_sits_after_the_ci_gate_commit_and_before_qa_audit(self):
        ci_audit = _pos(self, self.verify, "### CI Gate Audit")
        commit = _pos(self, self.verify, "`[chore] apply CI-gate fixes`")
        step2a = _pos(self, self.verify, self.HEADING)
        step2 = _pos(self, self.verify, "### Step 2: QA Audit")
        self.assertLess(ci_audit, step2a)
        self.assertLess(commit, step2a)
        self.assertLess(step2a, step2)

    def test_dispatches_ui_auditor(self):
        self.assertIn(f'subagent_type: "{_themed("ui-auditor")}"', self.step2a)

    def test_confidence_routing(self):
        for tag in ("[VERIFIED]", "[INFERRED]", "approximate", "[UNVERIFIED]"):
            with self.subTest(tag=tag):
                self.assertIn(tag, self.step2a)
        clauses = re.split(r"[;.]\s", _paragraph_with(self, self.step2a, "[UNVERIFIED]"))
        to_builder = next((c for c in clauses if "[VERIFIED]" in c), "")
        to_user = next((c for c in clauses if "[UNVERIFIED]" in c), "")
        builder = _themed("builder")
        self.assertIn(builder, to_builder)
        self.assertIn("[INFERRED]", to_builder)
        self.assertIn("approximate", to_user)
        self.assertIn("user", to_user.lower())
        self.assertNotIn(builder, to_user)

    def test_at_most_two_fix_rounds(self):
        self.assertRegex(self.flat, r"(?i)(max(imum)?|at most)\s+(2|two)\s+(fix\s+)?rounds?")

    def test_fixes_rerun_step1_before_ui_auditor(self):
        m = re.search(r"(?i)re-?run step 1[^.]*", self.flat)
        self.assertIsNotNone(m, "Step 2a does not re-run Step 1 after fixes")
        rerun = m.group(0)
        self.assertIn(_themed("qa-guard"), rerun)
        self.assertLess(rerun.find(_themed("qa-guard")), rerun.find(_themed("ui-auditor")))

    def test_server_pid_recovery(self):
        self.assertIn("server.pid", self.step2a)
        self.assertIn("nescio-qa/ui/", self.flat)
        self.assertIn("MSYS_NO_PATHCONV=1 taskkill /T /F /PID", self.flat)

    def test_design_values_are_captured_to_sisyphus_design(self):
        self.assertIn(".sisyphus/design/", self.step2a)
        self.assertIn("get_variable_defs", self.step2a)

    def test_recovery_reverifies_start_time_and_name_or_group_before_killing(self):
        _assert_recovery_gated_on_identity(
            self, _paragraph_with(self, self.step2a, "server.pid"))

    def test_recovery_reads_server_pid_from_this_dispatchs_run_only(self):
        _assert_recovery_reads_its_own_run(
            self, _paragraph_with(self, self.step2a, "server.pid"))

    def test_recovery_posix_identity_matches_the_charters_two_fields(self):
        charter = _lead_bullet(_section(_read("ui-auditor"), "## Process Lifecycle", "## "),
                               "Record it.")
        for where, text in (("charter", charter), ("orchestrator", self.flat)):
            with self.subTest(where=where):
                shape = re.search(r"POSIX[^`]*`(<pid>\|<[^>|]+>)`|`(<pid>\|<[^>|]+>)` \(`ps -o",
                                  text)
                self.assertIsNotNone(shape, "no two-field POSIX identity shape")
                pid, start = (shape.group(1) or shape.group(2)).split("|")
                self.assertEqual(pid, "<pid>")
                self.assertIn("start", start)

    def test_recovery_identity_has_the_charters_three_fields(self):
        charter = _lead_bullet(_section(_read("ui-auditor"), "## Process Lifecycle", "## "),
                               "Record it.")
        shapes = [re.search(r"<pid>\|<[^>]+>\|<[^>]+>", t)
                  for t in (charter, self.flat)]
        for where, shape in zip(("charter", "orchestrator"), shapes):
            with self.subTest(where=where):
                self.assertIsNotNone(shape, "no <pid>|<start>|<name> identity shape")
                pid, start, name = shape.group(0).split("|")
                self.assertEqual(pid, "<pid>")
                self.assertIn("start", start)
                self.assertIn("name", name)


class PidIdentityAndPathPrivacyTest(unittest.TestCase):
    """Server PID identity check and no-absolute-path rule (commits 29ec454, 67f6eb3).

    Windows reused a killed server's PID for an unrelated process within
    minutes, so a bare PID in ``server.pid`` could aim a later kill at someone
    else's program. On POSIX the process name changes as setsid, sh and the
    server exec one another, so the identity there is the start time plus a
    group ID equal to the PID. Reports are committed, so an absolute local path
    in one leaks the local username.
    """

    @classmethod
    def setUpClass(cls):
        cls.text = _read("ui-auditor")
        cls.lifecycle = _section(cls.text, "## Process Lifecycle", "## ")
        cls.privacy = _section(cls.text, "## Privacy", "## ")
        cls.report = _section(cls.text, "## Report", "## ")
        orchestrator = _read("orchestrator")
        step2a = _section(_section(orchestrator, "## PHASE 5: VERIFY", "## "),
                          OrchestratorStep2aTest.HEADING, "### ")
        cls.recovery = next((" ".join(p.split()) for p in re.split(r"\n\s*\n", step2a)
                             if "server.pid" in p), "")

    def _template_line(self, prefix: str) -> str:
        line = next((ln for ln in self.report.splitlines() if ln.startswith(prefix)), "")
        self.assertTrue(line, f"no {prefix!r} line in the report template")
        return line

    # -- server.pid identity --------------------------------------------------

    def test_server_pid_records_start_time_and_windows_name_or_posix_group(self):
        _assert_pid_identity_recorded(self, self.lifecycle)

    def test_identity_never_includes_the_command_line(self):
        _assert_identity_excludes_command_line(self, self.text)

    def test_every_kill_is_gated_on_a_matching_identity(self):
        _assert_kill_gated_on_identity(self, self.lifecycle)

    def test_cleanup_reports_the_identity_check_or_a_stale_pid(self):
        line = self._template_line("- PID killed:")
        self.assertIn("identity check", line)
        self.assertIn("stale PID, not killed", line)

    # -- No absolute local path in the report ---------------------------------

    def test_privacy_forbids_any_absolute_local_path_in_the_report(self):
        rule = _lead_bullet(self.privacy, "No absolute local path")
        self.assertTrue(rule, "no **No absolute local path** rule in Privacy")
        lower = rule.lower()
        self.assertIn("anywhere in the report", lower)
        self.assertIn("basename", lower)
        self.assertIn("`$TMPDIR/tmp.XXXX`", rule)
        self.assertIn("store-relative", lower)
        self.assertIn("`ui/<run>`", rule)
        self.assertIn("cleanup", lower)

    def test_cleanup_names_the_scratch_dir_by_basename(self):
        line = self._template_line("- Scratch dir removed:")
        self.assertIn("`$TMPDIR/tmp.XXXX`", line)
        self.assertIn("basename", line.lower())
        self.assertIn("never an absolute path", line.lower())
        self.assertNotIn("exact path", line.lower())

    def test_report_template_carries_no_absolute_path_literal(self):
        for pattern in (r"\b[A-Za-z]:[\\/]", r"(?<![\w$])/(home|Users|tmp)/", r"~/"):
            with self.subTest(pattern=pattern):
                self.assertNotRegex(self.report, pattern)

    # -- The pins bite --------------------------------------------------------

    def _assert_bites(self, check, original: str, mutated: str) -> None:
        self.assertNotEqual(original, mutated, "mutation did not change the text")
        check(self, original)  # sanity: the real text passes
        with self.assertRaises(AssertionError):
            check(self, mutated)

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


class LifecycleRulesBiteTest(unittest.TestCase):
    """The lifecycle pins the reviewer found missing fail when their rule goes.

    Each mutation is applied to the loaded charter text in memory only.
    """

    @classmethod
    def setUpClass(cls):
        cls.lifecycle = _section(_read("ui-auditor"), "## Process Lifecycle", "## ")

    _assert_bites = PidIdentityAndPathPrivacyTest._assert_bites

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
        for name, old in (("ps read", "-p <pid> |"), ("compare", '= "<pid>"'),
                          ("kill", "kill -TERM <pid>")):
            with self.subTest(mutation=name):
                vacuous = m.group(1).replace(old, old.replace("<pid>", "$P"), 1)
                self._assert_bites(_assert_shell_var_only_in_start_block, text,
                                   text.replace(m.group(1), vacuous, 1))

    def test_unquoting_the_windows_start_path_fails_the_windows_start_pin(self):
        self._assert_bites(_assert_windows_start_detached, self.lifecycle,
                           self.lifecycle.replace(r"""'\"$W\start.cmd\"'""",
                                                  r"'$W\start.cmd'", 1))


if __name__ == "__main__":
    unittest.main()
