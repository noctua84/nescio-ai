"""Shared fixture for the pre-PR QA gate tests (test_pr_qa_gate*.py).

Every test gets a throwaway git repo with a bare ``origin`` (so ``origin/main``
resolves) and is left on a ``feature`` branch whose delta to ``origin/main`` is a
source change, i.e. a delta the gate must never exempt. Records are written with
the real ``qa_verdict_store.write_record`` into ``<repo>/.git/nescio-qa`` and
point at a real, untracked report file whose header carries the
``**Commit:**`` / ``**Tree:**`` / ``**Verdict:**`` fields.
"""
import atexit
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hooks import pr_qa_gate as gate  # noqa: E402  (puts hooks/ on sys.path)

import pr_command_parse  # noqa: E402
import qa_verdict_store as qstore  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "hooks" / "pr_qa_gate.py"
OVERRIDE = "QA-Override: user said 'ship it without review'"

# Variables that would point git at some other repository than the temp one.
_GIT_STEERING = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                 "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES")


def _force_remove(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)  # git marks its object files read-only on Windows
    func(path)


def _rmtree(path: Path) -> None:
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_force_remove)
    else:  # pragma: no cover
        shutil.rmtree(path, onerror=_force_remove)


_TEMPLATE: list[Path] = []


def _template(case: "GateRepoCase") -> Path:
    """Build the template repo once per process; removed at interpreter exit."""
    if not _TEMPLATE:
        root = Path(tempfile.mkdtemp(prefix="prqa-template-")).resolve()
        atexit.register(_rmtree, root)
        case.build_repo(root)
        _TEMPLATE.append(root)
    return _TEMPLATE[0]


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout.strip()


class GateRepoCase(unittest.TestCase):
    """Base class: ``self.repo`` is on ``feature`` with an un-exempt delta."""

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in _GIT_STEERING:
            os.environ.pop(key, None)
        self.tmp = Path(tempfile.mkdtemp(prefix="prqa-")).resolve()
        self.addCleanup(_rmtree, self.tmp)
        (self.tmp / "no-hooks").mkdir()
        os.environ.update({
            "GIT_AUTHOR_NAME": "QA Test", "GIT_AUTHOR_EMAIL": "qa@example.invalid",
            "GIT_COMMITTER_NAME": "QA Test", "GIT_COMMITTER_EMAIL": "qa@example.invalid",
            "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "3",
            "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
            "GIT_CONFIG_KEY_1": "core.hooksPath",
            "GIT_CONFIG_VALUE_1": (self.tmp / "no-hooks").as_posix(),
            "GIT_CONFIG_KEY_2": "core.autocrlf", "GIT_CONFIG_VALUE_2": "false",
        })
        self.repo = self.make_repo("repo")

    # --- repo building -------------------------------------------------------
    def make_repo(self, name: str) -> Path:
        """A fresh repo + bare origin, on ``feature`` one source commit past main.

        Copied from a template built once per process: building it from scratch
        costs about ten git calls, which is slow on Windows.
        """
        template = _template(self)
        origin, repo = self.tmp / f"{name}-origin.git", self.tmp / name
        shutil.copytree(template / "repo-origin.git", origin)
        shutil.copytree(template / "repo", repo)
        config = repo / ".git" / "config"
        text = config.read_text(encoding="utf-8")
        old = (template / "repo-origin.git").as_posix()
        self.assertIn(old, text, "template origin url not found in .git/config")
        config.write_text(text.replace(old, origin.as_posix()), encoding="utf-8")
        return repo

    def build_repo(self, root: Path) -> None:
        origin, repo = root / "repo-origin.git", root / "repo"
        git(root, "init", "-q", "--bare", "-b", "main", str(origin))
        git(root, "init", "-q", "-b", "main", str(repo))
        self.commit(repo, {"README.md": "# demo\n", "src/app.py": "print('base')\n",
                           "src/a.py": "A = 1\n"}, "base")
        git(repo, "remote", "add", "origin", origin.as_posix())
        git(repo, "push", "-q", "-u", "origin", "main")
        git(repo, "checkout", "-q", "-b", "feature")
        self.commit(repo, {"src/app.py": "print('feature')\n"}, "feature work")

    def commit(self, repo: Path, files: dict, msg: str) -> str:
        """Write (or, for a None value, delete) ``files`` and commit only those."""
        for rel, content in files.items():
            path = repo / rel
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")
        git(repo, "add", "-A", "--", *files)
        git(repo, "commit", "-q", "-m", msg)
        return git(repo, "rev-parse", "HEAD")

    def branch(self, name: str, start: str = "main", repo: Path | None = None) -> None:
        git(repo or self.repo, "checkout", "-q", "-b", name, start)

    def rev(self, ref: str = "HEAD", repo: Path | None = None) -> str:
        return git(repo or self.repo, "rev-parse", ref)

    # --- verdict records -----------------------------------------------------
    def record(self, ref: str = "HEAD", verdict: str = "PASS", *,
               repo: Path | None = None, header: dict | None = None,
               write_report: bool = True) -> Path:
        """Record ``verdict`` for ``ref``'s tree; return the report path."""
        repo = repo or self.repo
        sha, tree = self.rev(ref, repo), self.rev(f"{ref}^{{tree}}", repo)
        report = repo / ".sisyphus" / "reviews" / f"qa-{tree[:10]}.md"
        fields = {"commit": sha, "tree": tree, "verdict": verdict, **(header or {})}
        if write_report:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(
                "# QA report\n\n"
                f"**Commit:** {fields['commit']}\n**Tree:** {fields['tree']}\n"
                f"**Verdict:** {fields['verdict']}\n\n## Findings\n\nNone.\n",
                encoding="utf-8", newline="\n")
        written = qstore.write_record(self.store(repo), {
            "schema": qstore.SCHEMA, "tree": tree, "sha": sha, "verdict": verdict,
            "report_path": str(report), "counts": qstore.count([]),
            "unverified_blockers": 0, "ts": time.time(),
        })
        self.assertIsNotNone(written, "fixture could not write the record")
        return report

    def store(self, repo: Path | None = None) -> Path:
        found = qstore.store_dir(repo or self.repo)
        self.assertIsNotNone(found, "fixture repo has no store dir")
        return found

    def override_lines(self, repo: Path | None = None) -> list[dict]:
        log = self.store(repo) / "overrides.log"
        if not log.is_file():
            return []
        return [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines()
                if ln.strip()]

    # --- events and verdicts -------------------------------------------------
    def bash(self, command: str, cwd: Path | str | None = None,
             tool: str = "Bash") -> dict:
        return {"hook_event_name": "PreToolUse", "tool_name": tool,
                "tool_input": {"command": command},
                "cwd": str(cwd if cwd is not None else self.repo)}

    def mcp(self, tool_input: dict, cwd: Path | None = None,
            tool: str = "mcp__github__create_pull_request") -> dict:
        return {"hook_event_name": "PreToolUse", "tool_name": tool,
                "tool_input": tool_input, "cwd": str(cwd or self.repo)}

    def run_gate(self, event: dict) -> tuple[str | None, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = gate.evaluate(event)
        return result, err.getvalue()

    def assert_allow(self, event: dict) -> str:
        result, err = self.run_gate(event)
        self.assertIsNone(result, f"expected allow, got deny: {result}")
        return err

    def assert_deny(self, event: dict, *needles: str) -> str:
        result, _ = self.run_gate(event)
        self.assertIsInstance(result, str, "expected a deny reason, got allow")
        self.assertTrue(result.strip())
        for needle in needles:
            self.assertIn(needle.lower(), result.lower())
        return result

    @contextlib.contextmanager
    def no_parse_no_git(self):
        """Fail loudly if the parser or any subprocess is reached."""
        boom = AssertionError("must not be reached")
        with mock.patch.object(gate, "parse", side_effect=boom) as gate_parse, \
                mock.patch.object(pr_command_parse, "parse", side_effect=boom) as mod_parse, \
                mock.patch("subprocess.run", side_effect=boom) as run, \
                mock.patch("subprocess.Popen", side_effect=boom) as popen:
            yield {"gate.parse": gate_parse, "pr_command_parse.parse": mod_parse,
                   "subprocess.run": run, "subprocess.Popen": popen}
