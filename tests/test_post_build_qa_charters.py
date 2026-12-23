"""Charter pins for the post-build QA flow (plan TA5).

Agent behaviour is prose, so what is pinned here is the wording the rest of the
flow depends on: the reviewer's report header is parsed by
``scripts/record_qa_verdict.py``, the gate (``hooks/pr_qa_gate.py``) keys on the
recorded verdict, and the orchestrator's VERIFY/DELIVER order decides whether a
verdict exists by the time a PR is opened.

File names and agent names inside the prose are resolved through
``test_agent_definitions._themed`` so the pins hold on an instance that has run
``apply_theme.py``.
"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
from test_agent_definitions import AGENTS_DIR, _themed  # noqa: E402


def _read(functional_name: str) -> str:
    return (AGENTS_DIR / f"{_themed(functional_name)}.md").read_text(encoding="utf-8")


def _section(text: str, start_heading: str, next_heading_level: str) -> str:
    """Text from the line starting ``start_heading`` up to the next heading of
    ``next_heading_level`` (e.g. ``"## "``) or the end of the file.

    Fence-aware: lines inside a ``` block are prose templates (a report
    skeleton, a prompt), never section boundaries of the charter itself.
    """
    lines = text.splitlines(keepends=True)
    in_fence = False
    start = None
    out = []
    for line in lines:
        is_fence = line.lstrip().startswith("```")
        if start is None:
            if not in_fence and line.startswith(start_heading):
                start = True
                out.append(line)
        elif not in_fence and not is_fence and line.startswith(next_heading_level) \
                and not line.startswith(next_heading_level.strip() + "#"):
            break
        else:
            out.append(line)
        if is_fence:
            in_fence = not in_fence
    if start is None:
        raise AssertionError(f"heading not found: {start_heading!r}")
    return "".join(out)


def _between(case: unittest.TestCase, text: str, start: str, end: str) -> str:
    """Raw text from ``start`` up to ``end`` — for spans inside a fenced template."""
    i = _pos(case, text, start)
    j = _pos(case, text[i:], end)
    return text[i: i + j]


def _pos(case: unittest.TestCase, haystack: str, needle: str) -> int:
    i = haystack.find(needle)
    case.assertNotEqual(i, -1, f"missing: {needle!r}")
    return i


class ReviewerCharterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = _read("reviewer")
        cls.methodology = _section(cls.text, "## Review Methodology", "## ")
        cls.report_format = _section(cls.text, "## Report Format", "## ")

    def test_passes_7_and_8_are_plan_conformance_then_performance(self):
        p7 = _pos(self, self.methodology, "### 7. Plan Conformance")
        p8 = _pos(self, self.methodology, "### 8. Performance")
        self.assertLess(p7, p8)

    def test_plan_conformance_has_the_no_plan_na_rule(self):
        conformance = _section(self.methodology, "### 7. Plan Conformance", "### ")
        self.assertIn("N/A — no plan provided", conformance)
        # The N/A is neither a finding nor a FAIL by itself.
        self.assertRegex(conformance, r"never a\s+finding")
        self.assertRegex(conformance, r"never a FAIL")

    def test_report_template_has_a_plan_conformance_section_with_na(self):
        section = _between(self, self.report_format, "## Plan Conformance",
                           "## Regression Check Results")
        self.assertIn("N/A — no plan provided", section)

    def test_report_header_has_commit_tree_and_verdict_in_order(self):
        header = _between(self, self.report_format, "# QA Audit Report:",
                          "## Executive Summary")
        commit = _pos(self, header, "**Commit:**")
        tree = _pos(self, header, "**Tree:**")
        verdict = _pos(self, header, "**Verdict:**")
        self.assertLess(commit, tree)
        self.assertLess(tree, verdict)
        self.assertIn("git rev-parse HEAD^{tree}", header)

    def test_verdict_line_offers_all_four_verdicts_including_none(self):
        line = re.search(r"^\*\*Verdict:\*\*[^\n]*$", self.report_format, re.MULTILINE)
        self.assertIsNotNone(line)
        values = [v.strip() for v in line.group(0)[len("**Verdict:**"):].split("|")]
        self.assertEqual(values[:3], ["PASS", "PASS_WITH_FINDINGS", "FAIL"])
        self.assertTrue(values[3].startswith("NONE — "), values)

    def test_none_verdict_is_for_a_target_other_than_clean_head_and_skips_recorder(self):
        self.assertIn("**Verdict:** NONE — <reason>", self.text)
        m = re.search(r"^Write `\*\*Verdict:\*\* NONE[^\n]*$", self.text, re.MULTILINE)
        self.assertIsNotNone(m)
        self.assertIn("clean HEAD", m.group(0))
        self.assertIn("do not run the recorder", m.group(0))

    def test_recorder_invocation_passes_the_report(self):
        self.assertRegex(self.text, r"record_qa_verdict\.py\"? --report <path>")

    def test_re_review_mode_names_the_trigger_and_writes_a_new_hhmm_report(self):
        rereview = _section(self.text, "## Re-review Mode", "## ")
        self.assertIn("`Re-review of: <prior report>`", rereview)
        self.assertIn("docs/reports/YYYY-MM-DD-HHMM-<topic>.md", rereview)
        self.assertIn("never overwrite", rereview)
        for field in ("**Commit:**", "**Tree:**", "**Verdict:**"):
            with self.subTest(field=field):
                self.assertIn(field, rereview)

    def test_default_report_path_carries_the_time(self):
        self.assertIn("docs/reports/YYYY-MM-DD-HHMM-<topic>.md", self.report_format)


class OrchestratorCharterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = _read("orchestrator")
        cls.verify = _section(cls.text, "## PHASE 5: VERIFY", "## ")
        cls.deliver = _section(cls.text, "## PHASE 6: DELIVER", "## ")
        cls.qa_guard = _themed("qa-guard")
        cls.reviewer = _themed("reviewer")

    def test_verify_order_docs_then_ci_gate_then_ci_commit_then_qa_audit(self):
        docs = _pos(self, self.verify, "### Step 0: Documentation Update")
        ci_gate = _pos(self, self.verify, f"### Step 1: CI Gate — dispatch `{self.qa_guard}`")
        audit = _pos(self, self.verify, f"### CI Gate Audit (after a `{self.qa_guard}` wave)")
        commit = _pos(self, self.verify, "`[chore] apply CI-gate fixes`")
        qa = _pos(self, self.verify, "### Step 2: QA Audit")
        self.assertLess(docs, ci_gate)
        self.assertLess(ci_gate, audit)
        self.assertLess(audit, commit)
        self.assertLess(commit, qa)

    def test_ci_gate_dispatches_qa_guard_and_qa_audit_dispatches_reviewer(self):
        step1 = _section(self.verify, "### Step 1: CI Gate", "### ")
        step2 = _section(self.verify, "### Step 2: QA Audit", "### ")
        self.assertIn(f'subagent_type: "{self.qa_guard}"', step1)
        self.assertIn(f'subagent_type: "{self.reviewer}"', step2)

    def test_ci_gate_audit_ends_by_committing_the_fixes(self):
        audit = _section(self.verify, "### CI Gate Audit", "### ")
        commit = _pos(self, audit, "**Commit the fixes.**")
        self.assertIn("`[chore] apply CI-gate fixes`", audit[commit:])
        self.assertIn("never `git add -A`", audit[commit:])
        # Committing is the audit's last step: nothing after it is another
        # instruction block.
        self.assertNotIn("```", audit[commit:])

    def test_qa_audit_is_mandatory_before_any_pr_and_names_the_gate(self):
        step2 = _section(self.verify, "### Step 2: QA Audit", "### ")
        self.assertIn("**Mandatory before any PR.**", step2)
        self.assertIn("`pr_qa_gate`", step2)
        self.assertIn("committed tree", step2)
        self.assertIn("Commit/Tree/Verdict", step2)
        self.assertIn("Re-review of: <prior report>", step2)

    def test_skip_rule_requires_a_qa_override_quoting_the_user(self):
        degradation = _section(self.text, "### Graceful Degradation", "### ")
        skip = [ln for ln in degradation.splitlines() if "skip" in ln.lower()]
        self.assertTrue(skip, "no skip rule in Graceful Degradation")
        rule = " ".join(skip)
        self.assertIn("VERIFY Step 2", rule)
        self.assertIn("`QA-Override: <reason>`", rule)
        self.assertIn("user's own words", rule)

    def test_deliver_opens_the_pr_with_body_file(self):
        self.assertIn("gh pr create --body-file", self.deliver)

    def test_deliver_adds_an_override_only_on_explicit_user_instruction(self):
        line = next((ln for ln in self.deliver.splitlines() if "QA-Override" in ln), "")
        self.assertIn("explicit instruction", line)

    def test_deliver_has_no_documentation_update_heading(self):
        self.assertNotRegex(self.deliver, r"(?m)^#+ [^\n]*Documentation Update")

    def test_documentation_update_heading_appears_only_in_verify(self):
        headings = re.findall(r"(?m)^#+ [^\n]*Documentation Update[^\n]*$", self.text)
        self.assertEqual(len(headings), 1, headings)
        self.assertIn(headings[0], self.verify)


if __name__ == "__main__":
    unittest.main()
