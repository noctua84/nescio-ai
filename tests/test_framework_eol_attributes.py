"""Synced framework directories carry their own LF line-ending policy.

An instance syncs `agents/`, `scripts/`, ... from upstream but never receives the
root `.gitattributes`. With Git for Windows' `core.autocrlf=true` and no
attribute, LF-in-index files check out as CRLF and break the tier renderer and
the shebang/LF checks. A nested `.gitattributes` in each synced directory makes
the policy travel with the directory.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sync_from_upstream as sfu  # noqa: E402

POLICY = "* text=auto eol=lf"
# A nested `* text=auto` re-enables `text` inside the directory, overriding the
# root `binary` rules, so the nested file has to repeat them.
BINARY_LINES = [
    "*.woff2 binary",
    "*.ttf   binary",
    "*.otf   binary",
    "*.png   binary",
    "*.ico   binary",
    "*.pdf   binary",
]


def _synced_dirs():
    return [p for p in sfu.FRAMEWORK_PATHS if (ROOT / p).is_dir()]


def _active_lines(path: Path):
    text = path.read_bytes().decode("utf-8")
    return [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]


class NestedAttributesPinTest(unittest.TestCase):
    def test_framework_paths_include_directories(self):
        # Guard against the pin below passing vacuously.
        self.assertIn("agents", _synced_dirs())
        self.assertIn("scripts", _synced_dirs())

    def test_every_synced_directory_pins_lf(self):
        for rel in _synced_dirs():
            with self.subTest(directory=rel):
                attr = ROOT / rel / ".gitattributes"
                self.assertTrue(attr.is_file(), f"{rel}/.gitattributes is missing")
                self.assertIn(POLICY, _active_lines(attr))

    def test_every_synced_directory_keeps_binary_rules(self):
        for rel in _synced_dirs():
            with self.subTest(directory=rel):
                active = _active_lines(ROOT / rel / ".gitattributes")
                for line in BINARY_LINES:
                    self.assertIn(line, active)

    def test_nested_attribute_files_are_byte_identical(self):
        # One policy, seven copies: any drift (e.g. an extra `*.md eol=crlf` in
        # one directory) is a bug, so pin them against each other.
        dirs = _synced_dirs()
        self.assertGreater(len(dirs), 1)
        reference = (ROOT / dirs[0] / ".gitattributes").read_bytes()
        for rel in dirs[1:]:
            with self.subTest(directory=rel):
                self.assertEqual(
                    (ROOT / rel / ".gitattributes").read_bytes(),
                    reference,
                    f"{rel}/.gitattributes differs from {dirs[0]}/.gitattributes",
                )

    def test_root_gitattributes_stays_instance_owned(self):
        self.assertNotIn(".gitattributes", sfu.FRAMEWORK_PATHS)


class PlanSyncCarriesAttributesTest(unittest.TestCase):
    def test_plan_sync_adds_nested_gitattributes(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "dest"
            (dest / "agents").mkdir(parents=True)
            (dest / "install.py").write_text("# installer\n", encoding="utf-8")
            added, _updated, _deleted = sfu.plan_sync(ROOT, dest)
        added = {Path(x).as_posix() for x in added}
        for rel in _synced_dirs():
            with self.subTest(directory=rel):
                self.assertIn(f"{rel}/.gitattributes", added)
        self.assertNotIn(".gitattributes", added)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class CheckoutBehaviourTest(unittest.TestCase):
    """Real git, autocrlf=true, no root .gitattributes: what an instance sees."""

    def _checkout(self, with_attributes: bool) -> Path:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        src = tmp / "src"
        src.mkdir()
        _git(src, "init", "-q")
        _git(src, "config", "user.email", "t@example.invalid")
        _git(src, "config", "user.name", "t")
        # Store LF in the index regardless of platform or the host's autocrlf.
        _git(src, "config", "core.autocrlf", "false")
        for d in _synced_dirs():
            (src / d).mkdir()
            (src / d / "a.md").write_bytes(b"# a\nline\n")
            (src / d / "run.sh").write_bytes(b"#!/bin/sh\necho hi\n")
            if with_attributes:
                shutil.copyfile(ROOT / d / ".gitattributes", src / d / ".gitattributes")
        _git(src, "add", "-A")
        _git(src, "commit", "-q", "-m", "init")
        out = tmp / "out"
        _git(tmp, "-c", "core.autocrlf=true", "clone", "-q", str(src), str(out))
        return out

    def test_control_without_attributes_checks_out_crlf(self):
        out = self._checkout(with_attributes=False)
        for d in _synced_dirs():
            with self.subTest(directory=d):
                data = (out / d / "a.md").read_bytes()
                self.assertIn(
                    b"\r\n", data, "control case no longer reproduces the bug"
                )

    def test_with_nested_attributes_checks_out_lf(self):
        out = self._checkout(with_attributes=True)
        for d in _synced_dirs():
            for name in ("a.md", "run.sh"):
                with self.subTest(file=f"{d}/{name}"):
                    self.assertNotIn(b"\r", (out / d / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
