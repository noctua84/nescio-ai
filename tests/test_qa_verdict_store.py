"""Tests for hooks/qa_verdict_store.py — the library behind the PR QA gate.

Covers the TA1 contract: exempt paths, record round-trip and rejection of
corrupt records, the lenient report parser, the verdict truth table (D11),
integrity checks, and that ``append_override`` never raises.
"""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hooks import qa_verdict_store as store  # noqa: E402

TREE = "a" * 40
SHA = "b" * 40


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@example.invalid")
    _git(path, "config", "user.name", "Test")
    _git(path, "config", "commit.gpgsign", "false")
    (path / "README.md").write_text("hi\n", encoding="utf-8")
    _git(path, "add", "README.md")
    _git(path, "commit", "-m", "init")
    return path


def _record(**over) -> dict:
    rec = {"schema": 1, "sha": SHA, "tree": TREE, "verdict": "PASS",
           "report_path": "/abs/report.md", "counts": store.count([]),
           "unverified_blockers": 0, "ts": "2026-12-23T00:00:00Z"}
    rec.update(over)
    return rec


def _f(sev: str, conf: str, status: str = "New", title: str = "t") -> store.Finding:
    return store.Finding(sev, conf, status, title)


def _finding_md(sev: str, conf: str | None, status: str = "New",
                title: str = "Something") -> str:
    lines = [f"### [{sev.upper()}] {title}", "", "**Category:** Bug"]
    if conf is not None:
        lines.append(f"**Confidence:** [{conf.upper()}]")
    lines += [f"**Status:** {status}", "", "**Description:**", "words", ""]
    return "\n".join(lines)


class IsExemptTest(unittest.TestCase):
    def test_spec_table(self):
        table = {
            "docs/guide.md": True,
            "docs/app.tsx": False,
            "docs/img/x.PNG": True,
            ".sisyphus/x.py": True,
            "memory/a.json": True,
            "src/readme.md": False,
        }
        for path, want in table.items():
            with self.subTest(path=path):
                self.assertIs(store.is_exempt(path), want)

    def test_every_doc_extension_under_docs(self):
        for ext in store.DOC_EXTS:
            with self.subTest(ext=ext):
                self.assertTrue(store.is_exempt(f"docs/reports/x{ext}"))
                self.assertTrue(store.is_exempt(f"docs/reports/x{ext.upper()}"))

    def test_doc_extension_outside_docs_is_not_exempt(self):
        for path in ("README.md", "agents/reviewer.md", "notes/docs/x.md",
                     "mydocs/x.md", "src/img.png"):
            with self.subTest(path=path):
                self.assertFalse(store.is_exempt(path))

    def test_code_under_docs_is_not_exempt(self):
        for path in ("docs/conf.py", "docs/build.sh", "docs/x.json"):
            with self.subTest(path=path):
                self.assertFalse(store.is_exempt(path))

    def test_dir_prefix_must_be_a_whole_component(self):
        self.assertFalse(store.is_exempt("memoryx/a.json"))
        self.assertFalse(store.is_exempt(".sisyphusx/a.py"))

    def test_traversal_and_absolute_paths_are_not_exempt(self):
        for path in ("docs/../src/a.md", "memory/../src/a.py", "/docs/x.md",
                     "../docs/x.md"):
            with self.subTest(path=path):
                self.assertFalse(store.is_exempt(path))

    def test_bad_input_is_not_exempt_and_does_not_raise(self):
        for value in (None, "", 3, b"docs/x.md", ["docs/x.md"]):
            with self.subTest(value=value):
                self.assertFalse(store.is_exempt(value))


class RecordTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_path = Path(self._tmp.name) / "nescio-qa"

    def test_record_path(self):
        self.assertEqual(store.record_path(self.store_path, TREE),
                         self.store_path / f"{TREE}.json")

    def test_round_trip_creates_store_dir(self):
        rec = _record(verdict="PASS_WITH_FINDINGS", unverified_blockers=2)
        path = store.write_record(self.store_path, rec)
        self.assertEqual(path, store.record_path(self.store_path, TREE))
        self.assertTrue(path.is_file())
        self.assertEqual(store.read_record(self.store_path, TREE), rec)

    def test_write_leaves_no_temp_files(self):
        store.write_record(self.store_path, _record())
        store.write_record(self.store_path, _record(verdict="FAIL"))
        self.assertEqual([p.name for p in self.store_path.iterdir()], [f"{TREE}.json"])
        self.assertEqual(store.read_record(self.store_path, TREE)["verdict"], "FAIL")

    def test_missing_record_is_none(self):
        self.assertIsNone(store.read_record(self.store_path, TREE))

    def test_corrupt_record_is_none(self):
        store.write_record(self.store_path, _record())
        path = store.record_path(self.store_path, TREE)
        for body in ("{not json", "", "[]", "null", '"PASS"'):
            with self.subTest(body=body):
                path.write_text(body, encoding="utf-8")
                self.assertIsNone(store.read_record(self.store_path, TREE))

    def test_wrong_schema_unknown_verdict_or_bad_fields_read_as_none(self):
        bad = {
            "schema 2": _record(schema=2),
            "no schema": {k: v for k, v in _record().items() if k != "schema"},
            "verdict NONE": _record(verdict="NONE"),
            "verdict lower": _record(verdict="pass"),
            "tree mismatch": _record(tree="c" * 40),
            "empty sha": _record(sha=""),
            "no report_path": {k: v for k, v in _record().items() if k != "report_path"},
            "counts not dict": _record(counts=[]),
            "blockers bool": _record(unverified_blockers=True),
            "blockers str": _record(unverified_blockers="0"),
        }
        path = store.record_path(self.store_path, TREE)
        self.store_path.mkdir(parents=True)
        for name, rec in bad.items():
            with self.subTest(case=name):
                path.write_text(json.dumps(rec), encoding="utf-8")
                self.assertIsNone(store.read_record(self.store_path, TREE))

    def test_write_rejects_non_hex_tree_and_non_dict(self):
        for rec in (_record(tree="../../evil"), _record(tree="HEAD"),
                    _record(tree=None), "not a dict", None):
            with self.subTest(rec=rec):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertIsNone(store.write_record(self.store_path, rec))
        self.assertFalse(self.store_path.exists() and any(self.store_path.iterdir()))

    def test_read_rejects_non_hex_tree(self):
        self.assertIsNone(store.read_record(self.store_path, "../x"))
        self.assertIsNone(store.read_record(self.store_path, None))

    def test_write_to_unwritable_store_returns_none(self):
        blocker = Path(self._tmp.name) / "file"
        blocker.write_text("x", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(store.write_record(blocker, _record()))


class ReportHeaderTest(unittest.TestCase):
    def test_bold_header(self):
        text = (f"# QA Audit Report: x\n\n**Commit:** {SHA}\n**Tree:** {TREE}\n"
                "**Verdict:** PASS_WITH_FINDINGS\n")
        self.assertEqual(store.parse_report_header(text),
                         {"commit": SHA, "tree": TREE, "verdict": "PASS_WITH_FINDINGS"})

    def test_bold_markers_and_whitespace_optional(self):
        text = f"Commit: {SHA}\n  **Tree**:   {TREE}  \nVerdict:  fail\n"
        self.assertEqual(store.parse_report_header(text),
                         {"commit": SHA, "tree": TREE, "verdict": "FAIL"})

    def test_none_verdict_with_reason_reads_as_none(self):
        hdr = store.parse_report_header("**Verdict:** NONE — not HEAD\n")
        self.assertEqual(hdr["verdict"], "NONE")

    def test_missing_fields_are_none(self):
        self.assertEqual(store.parse_report_header("# nothing here\n"),
                         {"commit": None, "tree": None, "verdict": None})
        self.assertEqual(store.parse_report_header(None),
                         {"commit": None, "tree": None, "verdict": None})


class ParseFindingsTest(unittest.TestCase):
    def test_canonical_finding(self):
        [f] = store.parse_findings(_finding_md("critical", "verified", "Confirmed",
                                               title="Boom"))
        self.assertEqual(f, store.Finding("critical", "verified", "Confirmed", "Boom"))

    def test_finding_inside_fence_is_skipped(self):
        for fence in ("```", "~~~", "````"):
            with self.subTest(fence=fence):
                text = "\n".join([
                    "## Findings", "", fence + "markdown",
                    _finding_md("critical", "verified"), fence, "",
                    _finding_md("minor", "inferred", title="Real"),
                ])
                findings = store.parse_findings(text)
                self.assertEqual([(f.severity, f.title) for f in findings],
                                 [("minor", "Real")])

    def test_fenced_untagged_finding_does_not_raise(self):
        text = "```\n### [CRITICAL] example without a tag\n```\n"
        self.assertEqual(store.parse_findings(text), [])

    def test_confidence_with_and_without_brackets(self):
        for line, want in (("**Confidence:** [VERIFIED]", "verified"),
                           ("**Confidence:** VERIFIED", "verified"),
                           ("Confidence: inferred", "inferred"),
                           ("- **Confidence:** [ UNVERIFIED ]", "unverified"),
                           ("**Confidence:** UNVERIFIED — no repro", "unverified")):
            with self.subTest(line=line):
                text = f"### [MAJOR] x\n{line}\n**Status:** New\n"
                [f] = store.parse_findings(text)
                self.assertEqual(f.confidence, want)

    def test_confidence_tag_in_heading(self):
        [f] = store.parse_findings("### [MAJOR] [INFERRED] title\n**Status:** Open\n")
        self.assertEqual((f.severity, f.confidence, f.status), ("major", "inferred", "Open"))

    def test_heading_forms_case_insensitive(self):
        text = "\n".join([
            "### [critical] a", "Confidence: VERIFIED",
            "### Major: b", "Confidence: VERIFIED",
            "#### minor: c", "Confidence: VERIFIED",
            "### **[INFO]** d", "Confidence: VERIFIED",
        ])
        self.assertEqual([f.severity for f in store.parse_findings(text)],
                         ["critical", "major", "minor", "info"])

    def test_status_matched_by_prefix(self):
        for raw, want in (("Fixed (abc)", "Fixed"), ("Fixed (in abc123)", "Fixed"),
                          ("fixed", "Fixed"), ("Confirmed", "Confirmed"),
                          ("Open — still there", "Open"), ("New", "New")):
            with self.subTest(raw=raw):
                [f] = store.parse_findings(_finding_md("critical", "verified", raw))
                self.assertEqual(f.status, want)

    def test_missing_status_defaults_to_new(self):
        [f] = store.parse_findings("### [MINOR] x\n**Confidence:** VERIFIED\n")
        self.assertEqual(f.status, "New")

    def test_missing_confidence_raises_report_error(self):
        text = _finding_md("minor", "verified") + "\n" + _finding_md("major", None,
                                                                    title="Untagged")
        with self.assertRaises(store.ReportError) as ctx:
            store.parse_findings(text)
        self.assertIn("Untagged", str(ctx.exception))

    def test_finding_ends_at_next_same_level_heading(self):
        # The Confidence line under "## Notes" belongs to no finding.
        text = "### [MAJOR] x\n\n## Notes\n**Confidence:** VERIFIED\n"
        with self.assertRaises(store.ReportError):
            store.parse_findings(text)

    def test_subheading_stays_inside_the_finding(self):
        text = "### [MAJOR] x\n#### Evidence\n**Confidence:** INFERRED\n"
        [f] = store.parse_findings(text)
        self.assertEqual(f.confidence, "inferred")

    def test_non_finding_headings_are_ignored(self):
        text = "# Report\n## Executive Summary\n### Methodology\nConfidence: high\n"
        self.assertEqual(store.parse_findings(text), [])


class DeriveVerdictTest(unittest.TestCase):
    def test_truth_table(self):
        rows = [
            ([], "PASS"),
            ([_f("info", "verified")], "PASS"),
            ([_f("info", "unverified")], "PASS"),
            ([_f("minor", "verified")], "PASS_WITH_FINDINGS"),
            ([_f("minor", "unverified")], "PASS_WITH_FINDINGS"),
            ([_f("major", "verified")], "FAIL"),
            ([_f("major", "inferred")], "FAIL"),
            ([_f("critical", "verified")], "FAIL"),
            ([_f("critical", "inferred")], "FAIL"),
            ([_f("major", "unverified")], "PASS_WITH_FINDINGS"),
            ([_f("critical", "unverified")], "PASS_WITH_FINDINGS"),
            ([_f("critical", "unverified"), _f("major", "inferred")], "FAIL"),
            ([_f("critical", "verified", "Fixed")], "PASS"),
            ([_f("critical", "verified", "Fixed"), _f("minor", "inferred")],
             "PASS_WITH_FINDINGS"),
            ([_f("major", "verified", "Open")], "FAIL"),
            ([_f("major", "verified", "Confirmed")], "FAIL"),
            ([_f("minor", "verified", "Fixed"), _f("info", "verified")], "PASS"),
        ]
        for findings, want in rows:
            with self.subTest(findings=findings):
                self.assertEqual(store.derive_verdict(findings), want)

    def test_bad_input_is_pass(self):
        for value in (None, 3, "x", [object()]):
            with self.subTest(value=value):
                self.assertEqual(store.derive_verdict(value), "PASS")

    def test_unverified_only_blockers_counted(self):
        findings = [_f("critical", "unverified"), _f("major", "unverified"),
                    _f("major", "unverified", "Fixed"), _f("minor", "unverified"),
                    _f("major", "verified", "Fixed")]
        self.assertEqual(store.derive_verdict(findings), "PASS_WITH_FINDINGS")
        self.assertEqual(store.unverified_blockers(findings), 2)

    def test_unverified_blockers_zero_without_blockers(self):
        self.assertEqual(store.unverified_blockers([]), 0)
        self.assertEqual(store.unverified_blockers([_f("major", "verified")]), 0)
        self.assertEqual(store.unverified_blockers(None), 0)

    def test_derived_from_parsed_report_ignores_fenced_critical(self):
        text = ("```\n" + _finding_md("critical", "verified") + "```\n"
                + _finding_md("minor", "verified"))
        self.assertEqual(store.derive_verdict(store.parse_findings(text)),
                         "PASS_WITH_FINDINGS")


class CountTest(unittest.TestCase):
    def test_every_key_present_when_empty(self):
        counts = store.count([])
        self.assertEqual(set(counts), {"critical", "major", "minor", "info"})
        for sev in counts:
            self.assertEqual(counts[sev], {"verified": 0, "inferred": 0, "unverified": 0})

    def test_counts_exclude_fixed(self):
        counts = store.count([_f("major", "verified"), _f("major", "verified"),
                              _f("major", "inferred", "Fixed"), _f("info", "unverified")])
        self.assertEqual(counts["major"], {"verified": 2, "inferred": 0, "unverified": 0})
        self.assertEqual(counts["info"]["unverified"], 1)
        self.assertEqual(sum(sum(c.values()) for c in counts.values()), 3)


class VerifyIntegrityTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.report = Path(self._tmp.name) / "report.md"
        self.report.write_text(
            f"**Commit:** {SHA}\n**Tree:** {TREE}\n**Verdict:** PASS\n", encoding="utf-8")

    def _rec(self, **over):
        return _record(report_path=str(self.report), **over)

    def test_matching_report_is_none(self):
        self.assertIsNone(store.verify_integrity(self._rec()))

    def test_mismatches_give_a_reason(self):
        for field, value, word in (("sha", "c" * 40, "commit"),
                                   ("tree", "d" * 40, "tree"),
                                   ("verdict", "FAIL", "verdict")):
            with self.subTest(field=field):
                reason = store.verify_integrity(self._rec(**{field: value}))
                self.assertIsInstance(reason, str)
                self.assertIn(word, reason.lower())

    def test_edited_report_header_is_a_mismatch(self):
        rec = self._rec()
        self.report.write_text(
            f"**Commit:** {SHA}\n**Tree:** {TREE}\n**Verdict:** FAIL\n", encoding="utf-8")
        self.assertIn("verdict", store.verify_integrity(rec).lower())

    def test_missing_report(self):
        self.report.unlink()
        reason = store.verify_integrity(self._rec())
        self.assertIsInstance(reason, str)
        self.assertIn("missing", reason)

    def test_bad_record_returns_reason_not_raise(self):
        for rec in (None, {}, "x", {"report_path": 5}):
            with self.subTest(rec=rec):
                self.assertIsInstance(store.verify_integrity(rec), str)


class AppendOverrideTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_appends_json_lines(self):
        store_path = self.root / "nescio-qa"
        self.assertTrue(store.append_override(store_path, {"kind": "a", "reason": "r1"}))
        self.assertTrue(store.append_override(store_path, {"kind": "b", "reason": "r2"}))
        lines = (store_path / "overrides.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        entries = [json.loads(ln) for ln in lines]
        self.assertEqual([e["kind"] for e in entries], ["a", "b"])
        self.assertTrue(all("ts" in e for e in entries))

    def test_unwritable_store_returns_false_without_raising(self):
        blocker = self.root / "a-file"
        blocker.write_text("x", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ok = store.append_override(blocker / "nested", {"kind": "x"})
        self.assertFalse(ok)
        self.assertIn("override", err.getvalue())

    def test_unserialisable_entry_returns_false_without_raising(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(store.append_override(self.root, {"x": object()}))


class GitHelpersTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._env = os.environ.get("GIT_CEILING_DIRECTORIES")
        os.environ["GIT_CEILING_DIRECTORIES"] = str(self.root)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._env is None:
            os.environ.pop("GIT_CEILING_DIRECTORIES", None)
        else:
            os.environ["GIT_CEILING_DIRECTORIES"] = self._env

    def test_store_dir_none_outside_a_repo(self):
        plain = self.root / "plain"
        plain.mkdir()
        self.assertIsNone(store.store_dir(plain))
        self.assertIsNone(store.store_dir(self.root / "does-not-exist"))

    def test_store_dir_is_absolute_under_git_common_dir(self):
        repo = _init_repo(self.root / "repo")
        sub = repo / "src"
        sub.mkdir()
        want = (repo / ".git" / "nescio-qa").resolve()
        for cwd in (repo, sub):
            with self.subTest(cwd=cwd):
                got = store.store_dir(cwd)
                self.assertTrue(got.is_absolute())
                self.assertEqual(got.resolve(), want)

    def test_store_dir_shared_by_linked_worktree(self):
        repo = _init_repo(self.root / "repo")
        wt = self.root / "wt"
        _git(repo, "worktree", "add", "-b", "side", str(wt))
        self.assertEqual(store.store_dir(wt).resolve(),
                         (repo / ".git" / "nescio-qa").resolve())

    def test_resolve_ref_prefers_origin_then_local(self):
        repo = _init_repo(self.root / "repo")
        first = _git(repo, "rev-parse", "HEAD")
        (repo / "b.txt").write_text("b\n", encoding="utf-8")
        _git(repo, "add", "b.txt")
        _git(repo, "commit", "-m", "second")
        second = _git(repo, "rev-parse", "HEAD")
        _git(repo, "branch", "feat", second)
        self.assertEqual(store.resolve_ref(repo, "feat"), second)
        _git(repo, "update-ref", "refs/remotes/origin/feat", first)
        self.assertEqual(store.resolve_ref(repo, "feat"), first)
        self.assertIsNone(store.resolve_ref(repo, "nope"))
        self.assertIsNone(store.resolve_ref(repo, ""))
        self.assertIsNone(store.resolve_ref(repo, None))

    def test_resolve_ref_accepts_remote_qualified_full_ref_and_sha(self):
        repo = _init_repo(self.root / "repo")
        first = _git(repo, "rev-parse", "HEAD")
        (repo / "b.txt").write_text("b\n", encoding="utf-8")
        _git(repo, "add", "b.txt")
        _git(repo, "commit", "-m", "second")
        second = _git(repo, "rev-parse", "HEAD")
        _git(repo, "update-ref", "refs/remotes/origin/feat-a", first)
        _git(repo, "update-ref", "refs/remotes/upstream/feat-a", second)
        _git(repo, "branch", "x", second)
        self.assertEqual(store.resolve_ref(repo, "origin/feat-a"), first)
        self.assertEqual(store.resolve_ref(repo, "upstream/feat-a"), second)
        self.assertEqual(store.resolve_ref(repo, "refs/remotes/origin/feat-a"), first)
        self.assertEqual(store.resolve_ref(repo, "refs/heads/x"), second)
        self.assertEqual(store.resolve_ref(repo, first), first)
        self.assertEqual(store.resolve_ref(repo, second[:10]), second)
        self.assertIsNone(store.resolve_ref(repo, "origin/nope"))
        self.assertIsNone(store.resolve_ref(repo, "refs/heads/nope"))
        self.assertIsNone(store.resolve_ref(repo, "--all"))

    def test_resolve_ref_bare_branch_beats_sha_shaped_name(self):
        repo = _init_repo(self.root / "repo")
        first = _git(repo, "rev-parse", "HEAD")
        (repo / "b.txt").write_text("b\n", encoding="utf-8")
        _git(repo, "add", "b.txt")
        _git(repo, "commit", "-m", "second")
        second = _git(repo, "rev-parse", "HEAD")
        _git(repo, "branch", "cafe", second)
        self.assertEqual(store.resolve_ref(repo, "cafe"), second)
        self.assertEqual(store.resolve_ref(repo, first), first)

    def test_locate_store_not_a_repo_is_none_without_error(self):
        plain = self.root / "plain"
        plain.mkdir()
        self.assertEqual(store.locate_store(plain), (None, None))

    def test_locate_store_in_a_repo_has_no_error(self):
        repo = _init_repo(self.root / "repo")
        path, err = store.locate_store(repo)
        self.assertIsNone(err)
        self.assertEqual(path.resolve(), (repo / ".git" / "nescio-qa").resolve())

    def test_locate_store_missing_or_non_directory_cwd_is_an_error(self):
        afile = self.root / "afile"
        afile.write_text("x", encoding="utf-8")
        for cwd in (self.root / "does-not-exist", afile):
            with self.subTest(cwd=cwd):
                path, err = store.locate_store(cwd)
                self.assertIsNone(path)
                self.assertIn("not a directory", err)

    def test_locate_store_git_failures_are_errors_not_not_a_repo(self):
        plain = self.root / "plain"
        plain.mkdir()
        cases = {
            "timeout": (None, "", "git timed out after 3s"),
            "dubious": (128, "", "fatal: detected dubious ownership in repository at 'x'\n"
                                 "To add an exception for this directory, call: git config"),
            "crash": (134, "", ""),
            "empty": (0, "", ""),
        }
        for name, result in cases.items():
            with self.subTest(case=name), mock.patch.object(store, "_run_git",
                                                            return_value=result):
                path, err = store.locate_store(plain)
                self.assertIsNone(path)
                self.assertTrue(err, "an error cause must be given")
        with mock.patch.object(store, "_run_git", return_value=cases["dubious"]):
            self.assertIn("dubious ownership", store.locate_store(plain)[1])
            self.assertNotIn("\n", store.locate_store(plain)[1])

    def test_locate_store_git_not_runnable_is_an_error(self):
        plain = self.root / "plain"
        plain.mkdir()
        with mock.patch.object(store.subprocess, "run", side_effect=OSError("no git")):
            path, err = store.locate_store(plain)
        self.assertIsNone(path)
        self.assertIn("could not run", err)

    def test_store_dir_stays_total_on_errors(self):
        with mock.patch.object(store, "_run_git", return_value=(None, "", "timed out")):
            self.assertIsNone(store.store_dir(self.root))

    def test_default_base_order(self):
        repo = _init_repo(self.root / "repo")
        first = _git(repo, "rev-parse", "HEAD")
        self.assertIsNone(store.default_base(repo))
        _git(repo, "update-ref", "refs/remotes/origin/master", first)
        self.assertEqual(store.default_base(repo), first)
        (repo / "b.txt").write_text("b\n", encoding="utf-8")
        _git(repo, "add", "b.txt")
        _git(repo, "commit", "-m", "second")
        second = _git(repo, "rev-parse", "HEAD")
        _git(repo, "update-ref", "refs/remotes/origin/main", second)
        self.assertEqual(store.default_base(repo), second)
        _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
        self.assertEqual(store.default_base(repo), first)

    def test_helpers_total_outside_a_repo(self):
        plain = self.root / "plain"
        plain.mkdir()
        self.assertIsNone(store.resolve_ref(plain, "main"))
        self.assertIsNone(store.default_base(plain))


if __name__ == "__main__":
    unittest.main()
