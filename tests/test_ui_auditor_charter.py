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

    def test_windows_start_writes_pid_to_a_file_with_stdin_detached(self):
        line = next((ln for ln in self.lifecycle.splitlines()
                     if "powershell" in ln.lower() and "Start-Process" in ln), "")
        self.assertTrue(line, "no PowerShell Start-Process invocation")
        self.assertRegex(line, r"\.pid'")
        self.assertIn("</dev/null", line)

    def test_no_powershell_command_substitution_captures_the_pid(self):
        # A `$(powershell ...)` capture blocks until the server exits.
        self.assertNotRegex(self.text, r"(?i)\$\(\s*powershell")

    def test_windows_stop_is_tree_kill_by_pid_with_pathconv_disabled(self):
        self.assertIn("MSYS_NO_PATHCONV=1 taskkill /T /F /PID", self.lifecycle)

    def test_never_kills_by_process_name(self):
        self.assertNotRegex(self.text, r"(?i)taskkill[^\n]*/IM\b")
        self.assertNotRegex(self.text, r"\b(pkill|killall)\b")
        self.assertRegex(self.lifecycle, r"(?i)never by process name")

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


if __name__ == "__main__":
    unittest.main()
