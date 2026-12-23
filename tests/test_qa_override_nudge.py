"""The SessionStart QA-override nudge (`hooks/qa_override_nudge.py`, plan TA6).

Contract (plan A10 / TA6):
- ``override_nudge(event) -> str`` fires on ``source`` startup/resume only;
- it reads ``<store>/overrides.log`` (store = ``<repo>/.git/nescio-qa``) from the
  byte offset held in ``<store>/overrides.seen``;
- new entries produce "N QA override(s) logged since last session in <repo>",
  at most 5 ``<ts> <kind> — <reason>`` lines plus "(+K older)", and a closing
  hint to run the reviewer;
- the watermark advances, so the next session is silent;
- a corrupt log yields ""; a corrupt watermark reads as offset 0, so the
  entries repeat once and the rewritten watermark silences the next call;
  nothing ever raises;
- ``harvest_nudge.main`` prints the block in addition to its other reminders.

Each test builds its own throwaway git repo.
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
from pathlib import Path
from unittest import mock

from hooks import harvest_nudge  # noqa: E402  (puts hooks/ on sys.path)

# Bare name, never `hooks.`-qualified: harvest_nudge binds it by bare name (see
# the note at the top of tests/test_harvest_nudge.py).
import qa_override_nudge as qon  # noqa: E402

GIT = shutil.which("git")


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL)


@unittest.skipIf(GIT is None, "git is not installed")
class _RepoCase(unittest.TestCase):
    """A temp git repo with its QA store at ``<repo>/.git/nescio-qa``."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        _git_init(self.repo)
        self.store = self.repo / ".git" / "nescio-qa"
        self.store.mkdir()
        self.log = self.store / "overrides.log"
        self.seen = self.store / "overrides.seen"

    def _event(self, source="startup"):
        return {"source": source, "cwd": str(self.repo)}

    def _entry(self, i, **kw):
        e = {"ts": 1_780_000_000 + i * 60, "repo": "C:/work/demo-repo",
             "head": f"{i:040x}", "kind": "gh pr create",
             "reason": f"user said ship reason-{i:02d} without review"}
        e.update(kw)
        return e

    def _append(self, *entries):
        with open(self.log, "a", encoding="utf-8", newline="\n") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")


class OverrideNudgeTest(_RepoCase):
    def test_no_log_returns_empty(self):
        self.assertEqual(qon.override_nudge(self._event()), "")
        self.assertFalse(self.seen.exists())

    def test_no_store_returns_empty(self):
        shutil.rmtree(self.store)
        self.assertEqual(qon.override_nudge(self._event()), "")

    def test_outside_a_git_repo_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(
                qon.override_nudge({"source": "startup", "cwd": d}), "")

    def test_gated_sources_are_silent_and_do_not_advance(self):
        self._append(self._entry(1))
        for source in ("clear", "compact", None, "other"):
            with self.subTest(source=source):
                self.assertEqual(qon.override_nudge(self._event(source)), "")
        self.assertFalse(self.seen.exists())
        # The entry is still unseen for the next real session.
        self.assertIn("1 QA override(s)", qon.override_nudge(self._event("resume")))

    def test_new_entries_produce_the_block(self):
        self._append(self._entry(1), self._entry(2))
        msg = qon.override_nudge(self._event())
        lines = msg.splitlines()
        self.assertEqual(lines[0],
                         "2 QA override(s) logged since last session in C:/work/demo-repo")
        self.assertEqual(len(lines), 1 + 2 + 1)
        for line, i in zip(lines[1:3], (1, 2)):
            with self.subTest(i=i):
                self.assertIn("gh pr create — ", line)
                self.assertIn(f"reason-{i:02d}", line)
        self.assertIn("without a reviewer verdict", lines[-1])
        self.assertIn("reviewer", lines[-1])

    def test_block_is_capped_at_five_entry_lines_newest_first_kept(self):
        self._append(*(self._entry(i) for i in range(1, 8)))  # 7 entries
        msg = qon.override_nudge(self._event())
        lines = msg.splitlines()
        self.assertTrue(lines[0].startswith("7 QA override(s) logged since last session"))
        entry_lines = [ln for ln in lines if " — " in ln and "reason-" in ln]
        self.assertEqual(len(entry_lines), 5)
        # The five most recent are shown; the two oldest are summarised.
        for i in range(3, 8):
            self.assertIn(f"reason-{i:02d}", msg)
        for i in (1, 2):
            self.assertNotIn(f"reason-{i:02d}", msg)
        self.assertIn("(+2 older)", msg)
        self.assertEqual(len(lines), 1 + 5 + 1 + 1)

    def test_exactly_five_entries_has_no_older_line(self):
        self._append(*(self._entry(i) for i in range(1, 6)))
        msg = qon.override_nudge(self._event())
        self.assertNotIn("older)", msg)
        self.assertEqual(len(msg.splitlines()), 1 + 5 + 1)

    def test_watermark_advances_so_second_call_is_silent(self):
        self._append(self._entry(1))
        self.assertNotEqual(qon.override_nudge(self._event()), "")
        self.assertEqual(int(self.seen.read_text(encoding="utf-8").strip()),
                         self.log.stat().st_size)
        self.assertEqual(qon.override_nudge(self._event()), "")

    def test_only_entries_after_the_watermark_are_shown(self):
        self._append(self._entry(1))
        qon.override_nudge(self._event())
        self._append(self._entry(2))
        msg = qon.override_nudge(self._event())
        self.assertTrue(msg.startswith("1 QA override(s)"))
        self.assertIn("reason-02", msg)
        self.assertNotIn("reason-01", msg)

    def test_partial_trailing_line_is_left_for_next_time(self):
        self._append(self._entry(1))
        half = json.dumps(self._entry(2))
        with open(self.log, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(half[:20])
        msg = qon.override_nudge(self._event())
        self.assertTrue(msg.startswith("1 QA override(s)"))
        with open(self.log, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(half[20:] + "\n")
        msg = qon.override_nudge(self._event())
        self.assertTrue(msg.startswith("1 QA override(s)"))
        self.assertIn("reason-02", msg)

    def test_watermark_beyond_file_size_resets_to_start(self):
        self._append(self._entry(1))
        self.seen.write_text(str(self.log.stat().st_size + 10_000), encoding="utf-8")
        msg = qon.override_nudge(self._event())
        self.assertTrue(msg.startswith("1 QA override(s)"))

    def test_long_reason_is_truncated(self):
        self._append(self._entry(1, reason="x" * 5000))
        msg = qon.override_nudge(self._event())
        self.assertLess(len(msg), 1000)

    def test_repo_falls_back_to_cwd_when_entries_carry_none(self):
        self._append(self._entry(1, repo=None))
        msg = qon.override_nudge(self._event())
        self.assertIn(str(self.repo), msg.splitlines()[0])


class OverrideNudgeCorruptionTest(_RepoCase):
    def _assert_silent(self):
        try:
            result = qon.override_nudge(self._event())
        except Exception as exc:  # pragma: no cover - the failure being tested
            self.fail(f"override_nudge raised {exc!r}")
        self.assertEqual(result, "")

    def test_corrupt_log_returns_empty(self):
        cases = {
            "not json": b"this is not json\n{broken\n",
            "invalid utf-8": b"\xff\xfe\x00garbage\x80\n",
            "json but not objects": b"[1, 2]\n\"str\"\n42\nnull\n",
            "no newline at all": b'{"reason": "never completed"',
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                self.log.write_bytes(data)
                if self.seen.exists():
                    self.seen.unlink()
                self._assert_silent()

    def test_corrupt_log_lines_are_skipped_among_valid_ones(self):
        with open(self.log, "wb") as fh:
            fh.write(b"\xff garbage\n")
            fh.write((json.dumps(self._entry(1)) + "\n").encode("utf-8"))
            fh.write(b"{oops\n")
        msg = qon.override_nudge(self._event())
        self.assertTrue(msg.startswith("1 QA override(s)"))

    def test_log_that_is_a_directory_returns_empty(self):
        self.log.mkdir()
        self._assert_silent()

    def test_corrupt_watermark_repeats_once(self):
        # Plan TA6 as amended by the user: a corrupt watermark must not be
        # silent. It reads as offset 0, so the logged overrides are repeated
        # once, the watermark is rewritten to a valid offset, and the next
        # session is silent again. Nothing raises.
        self._append(self._entry(1))
        for name, data in {"text": "not-an-offset", "binary": "\x00\x01",
                           "negative": "-5", "empty": ""}.items():
            with self.subTest(case=name):
                self.seen.write_text(data, encoding="utf-8")
                try:
                    result = qon.override_nudge(self._event())
                except Exception as exc:  # pragma: no cover
                    self.fail(f"override_nudge raised {exc!r}")
                self.assertTrue(result.startswith("1 QA override(s)"), result)
                self.assertIn("reason-01", result)

                raw = self.seen.read_text(encoding="utf-8").strip()
                self.assertRegex(raw, r"^\d+$")
                self.assertEqual(int(raw), self.log.stat().st_size)

                self._assert_silent()

    def test_watermark_that_is_a_directory_never_raises(self):
        self._append(self._entry(1))
        self.seen.mkdir()
        try:
            result = qon.override_nudge(self._event())
        except Exception as exc:  # pragma: no cover
            self.fail(f"override_nudge raised {exc!r}")
        self.assertIsInstance(result, str)

    def test_garbage_events_never_raise(self):
        for event in ({}, {"source": "startup", "cwd": 12345},
                      {"source": "startup", "cwd": "\x00bad"},
                      {"source": ["startup"]}):
            with self.subTest(event=event):
                try:
                    result = qon.override_nudge(event)
                except Exception as exc:  # pragma: no cover
                    self.fail(f"override_nudge raised {exc!r}")
                self.assertIsInstance(result, str)

    def test_internal_failure_degrades_to_empty(self):
        self._append(self._entry(1))
        with mock.patch.object(qon, "_new_entries", side_effect=RuntimeError("boom")):
            self._assert_silent()


class HarvestNudgeMainIncludesOverrideTest(_RepoCase):
    def setUp(self):
        super().setUp()
        cfg = tempfile.TemporaryDirectory()
        self.addCleanup(cfg.cleanup)
        self.enterContext(mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": cfg.name}))

    def _run_main(self, source="startup"):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(self._event(source)))), \
                contextlib.redirect_stdout(out):
            rc = harvest_nudge.main()
        return rc, out.getvalue()

    def test_main_prints_the_override_block_once(self):
        self._append(self._entry(1), self._entry(2))
        rc, out = self._run_main()
        self.assertEqual(rc, 0)
        self.assertIn("2 QA override(s) logged since last session in C:/work/demo-repo", out)
        self.assertIn("reason-01", out)
        self.assertIn("reason-02", out)

        rc, out = self._run_main()
        self.assertEqual(rc, 0)
        self.assertNotIn("QA override(s)", out)

    def test_main_is_silent_about_overrides_without_a_log(self):
        rc, out = self._run_main()
        self.assertEqual(rc, 0)
        self.assertNotIn("QA override(s)", out)

    def test_main_does_not_surface_overrides_on_gated_source(self):
        self._append(self._entry(1))
        rc, out = self._run_main(source="compact")
        self.assertEqual(rc, 0)
        self.assertNotIn("QA override(s)", out)


if __name__ == "__main__":
    unittest.main()
