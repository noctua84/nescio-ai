"""Shared QA verdict store: the library behind the PR QA gate.

Used by ``hooks/pr_qa_gate.py`` (denies a PR without a verdict),
``scripts/record_qa_verdict.py`` (writes the record) and
``hooks/qa_override_nudge.py`` (re-surfaces overrides). A verdict is keyed on
the git tree hash and stored untracked at ``<git-common-dir>/nescio-qa/<tree>.json``,
shared by every worktree of a repo.

Every function except :func:`parse_findings` is **total**: it never raises and
returns None / False on bad input, because the gate runs inside a hook that must
not crash on a malformed record or a git failure. :func:`parse_findings` raises
:class:`ReportError` for a finding it cannot classify. Stdlib only.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterator, NamedTuple

SCHEMA = 1
VERDICTS = ("PASS", "PASS_WITH_FINDINGS", "FAIL")
SEVERITIES = ("critical", "major", "minor", "info")
CONFIDENCES = ("verified", "inferred", "unverified")

# D12: a delta made only of these is exempt from the gate. Paths are
# repo-relative and POSIX. Extensions never exempt a file outside docs/.
EXEMPT_DIRS = (".sisyphus/", "memory/")
DOCS_DIR = "docs/"
DOC_EXTS = (".md", ".mdx", ".rst", ".txt", ".png", ".jpg", ".svg")

_GIT_TIMEOUT = 3
_TREE_RE = re.compile(r"^[0-9a-fA-F]{4,64}$")


# --- exemptions ---
def is_exempt(path: object) -> bool:
    """True when a repo-relative POSIX path is plans, memory or docs prose."""
    try:
        p = path.replace("\\", "/").strip() if isinstance(path, str) else ""
        while p.startswith("./"):
            p = p[2:]
        if not p or p.startswith("/") or ".." in p.split("/"):
            return False
        return p.startswith(EXEMPT_DIRS) or (
            p.startswith(DOCS_DIR) and p.lower().endswith(DOC_EXTS))
    except Exception:
        return False


# --- git helpers ---
def _run_git(cwd: object, *args: str, env: dict | None = None) -> tuple[int | None, str, str]:
    """Run git in ``cwd``; ``(returncode, stdout, stderr)``.

    The return code is None when git could not run to completion (not found,
    timed out); ``stderr`` then holds the cause.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=_GIT_TIMEOUT, stdin=subprocess.DEVNULL, check=False, env=env,
        )
    except subprocess.TimeoutExpired:
        return None, "", f"git timed out after {_GIT_TIMEOUT}s"
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return None, "", f"git could not run: {exc}"
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def _git(cwd: object, *args: str) -> str | None:
    """Run git in ``cwd``; return stripped stdout, or None on any failure."""
    code, out, _err = _run_git(cwd, *args)
    return out if code == 0 else None


def _first_line(text: str, limit: int = 200) -> str:
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return line if len(line) <= limit else line[:limit - 3] + "..."


def locate_store(cwd: object) -> tuple[Path | None, str | None]:
    """``(store, error)`` for the repo containing ``cwd``; never raises.

    ``(path, None)``: the repo's ``<git-common-dir>/nescio-qa``.
    ``(None, None)``: git positively says ``cwd`` is not in a git repository.
    ``(None, cause)``: it could not be determined (missing cwd, git timeout or
    crash, dubious ownership, ...). A caller that gates must fail closed on this:
    only the "not a repository" answer may let a command through (D5).
    """
    try:
        if not os.path.isdir(str(cwd)):
            return None, f"{cwd} does not exist or is not a directory"
        # Force git's English messages: "not a git repository" is matched below.
        code, out, err = _run_git(
            cwd, "rev-parse", "--path-format=absolute", "--git-common-dir",
            env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"})
        if code is None:
            return None, err
        if code != 0:
            if "not a git repository" in err.lower():
                return None, None
            return None, _first_line(err) or f"git exited with status {code}"
        # git < 2.31 echoes the unknown flag and prints a cwd-relative path.
        lines = [ln for ln in out.splitlines() if ln.strip() and not ln.startswith("--")]
        if not lines:
            return None, "git printed no git directory"
        common = Path(lines[-1].strip())
        if not common.is_absolute():
            common = Path(os.path.abspath(Path(str(cwd)) / common))
        return common / "nescio-qa", None
    except Exception as exc:
        return None, f"unexpected error: {exc!r}"


def store_dir(cwd: object) -> Path | None:
    """``<git-common-dir>/nescio-qa`` for the repo containing ``cwd``, or None.

    None conflates "not a repository" with "could not tell"; a gate must use
    :func:`locate_store` to tell them apart.
    """
    return locate_store(cwd)[0]


def _rev(cwd: object, ref: str) -> str | None:
    return _git(cwd, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") or None


def resolve_ref(cwd: object, name: object) -> str | None:
    """Commit sha for ``name``, or None when it names nothing.

    Accepts a bare branch (origin first, then local), a remote-qualified branch
    (``origin/feat`` -> ``refs/remotes/origin/feat``), a full ref (``refs/...``)
    and a commit sha (full or abbreviated; a branch of that name wins).
    """
    name = name.strip() if isinstance(name, str) else ""
    if not name or name.startswith("-"):
        return None
    if name.startswith("refs/"):
        return _rev(cwd, name)
    found = (_rev(cwd, f"refs/remotes/origin/{name}") or _rev(cwd, f"refs/heads/{name}")
             or (_rev(cwd, f"refs/remotes/{name}") if "/" in name else None))
    if found or not _TREE_RE.match(name):
        return found
    return _rev(cwd, name)


def default_base(cwd: object) -> str | None:
    """Commit sha of the remote default branch, or None when none resolves."""
    refs = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main",
            "refs/remotes/origin/master")
    return next((sha for sha in map(lambda r: _rev(cwd, r), refs) if sha), None)


# --- records ---
def record_path(store: object, tree: object) -> Path:
    """``<store>/<tree>.json``."""
    return Path(str(store)) / f"{tree}.json"


def write_record(store: object, rec: object) -> Path | None:
    """Atomically write ``rec`` (tmp + ``os.replace``). Path, or None on failure."""
    tmp = None
    try:
        if not isinstance(rec, dict) or not _TREE_RE.match(str(rec.get("tree"))):
            return None
        dest = record_path(store, rec["tree"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, dest)
        return dest
    except (OSError, TypeError, ValueError) as exc:
        print(f"qa_verdict_store: cannot write record: {exc!r}", file=sys.stderr)
        if tmp:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
        return None


def _valid_record(rec: object, tree: str) -> bool:
    if not isinstance(rec, dict) or rec.get("schema") != SCHEMA:
        return False
    if rec.get("verdict") not in VERDICTS or rec.get("tree") != tree:
        return False
    blockers, ts = rec.get("unverified_blockers"), rec.get("ts")
    return (all(isinstance(rec.get(k), str) and rec[k] for k in ("sha", "report_path"))
            and isinstance(rec.get("counts"), dict)
            and isinstance(blockers, int) and not isinstance(blockers, bool)
            and isinstance(ts, (str, int, float)) and not isinstance(ts, bool))


def read_record(store: object, tree: object) -> dict | None:
    """The record for ``tree``, or None if missing, malformed, or wrong schema."""
    try:
        if not isinstance(tree, str) or not _TREE_RE.match(tree):
            return None
        rec = json.loads(record_path(store, tree).read_text(encoding="utf-8"))
        return rec if _valid_record(rec, tree) else None
    except Exception:
        return None


# --- report parsing ---
class ReportError(ValueError):
    """The report has a finding the parser cannot classify."""


class Finding(NamedTuple):
    severity: str    # critical | major | minor | info (lower-case)
    confidence: str  # verified | inferred | unverified (lower-case)
    status: str      # New | Confirmed | Open | Fixed, normalised first word
    title: str


_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.*)$")
_SEV = r"(critical|major|minor|info)"
_FINDING_RE = re.compile(
    rf"^\s*(#{{1,6}})\s*\**\s*(?:\[\s*{_SEV}\s*\]|{_SEV}\s*:)\s*\**\s*(.*?)\s*$",
    re.IGNORECASE)
_TAG = r"(unverified|inferred|verified)"
_TAG_RE = re.compile(rf"(?<![A-Za-z]){_TAG}(?![A-Za-z])", re.IGNORECASE)
_BRACKET_TAG_RE = re.compile(rf"\[\s*{_TAG}\s*\]", re.IGNORECASE)


def _field_re(name: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*(?:[-*>]\s*)?\**\s*{name}\s*\**\s*:\s*\**\s*(.*?)\s*$",
                      re.IGNORECASE)


_CONF_LINE, _STATUS_LINE = _field_re("Confidence"), _field_re("Status")
_HEADER_RES = {k: _field_re(k.capitalize()) for k in ("commit", "tree", "verdict")}


def _visible_lines(text: str) -> Iterator[str]:
    """Yield the lines of ``text`` that sit outside fenced code blocks."""
    fence = ""
    for line in text.splitlines():
        m = _FENCE_RE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not m.group(2).strip():
                fence = ""
        elif m:
            fence = m.group(1)
        else:
            yield line


def _first_token(value: str) -> str:
    words = value.strip().split(None, 1)
    return words[0].strip("*`[]()") if words else ""


def parse_report_header(text: object) -> dict[str, str | None]:
    """``{commit, tree, verdict}`` from the header; None for a missing field.

    First match wins; bold markers are optional. The verdict is the first word,
    upper-cased (``NONE — not HEAD`` reads as ``NONE``).
    """
    out: dict[str, str | None] = {"commit": None, "tree": None, "verdict": None}
    try:
        for line in _visible_lines(text if isinstance(text, str) else ""):
            for key, rx in _HEADER_RES.items():
                m = rx.match(line)
                tok = _first_token(m.group(1)) if m else ""
                if tok and out[key] is None:
                    out[key] = tok.upper() if key == "verdict" else tok.lower()
    except Exception:
        pass
    return out


def _status(value: str) -> str:
    word = re.match(r"[A-Za-z]*", value.strip("*`[]() ")).group(0).lower()
    for known in ("new", "confirmed", "open", "fixed"):
        if word.startswith(known):
            return known.capitalize()
    return word.capitalize() or "New"


def parse_findings(text: str) -> list[Finding]:
    """Parse a reviewer report's findings, leniently; skips fenced blocks.

    A finding is ``### [SEV] title`` or ``### SEV: title`` and runs to the next
    heading of the same or a higher level. Confidence is a ``Confidence:`` line
    or a ``[TAG]`` in the heading; ``Status:`` matches by prefix. A finding with
    no confidence tag raises :class:`ReportError`.
    """
    blocks: list[list] = []  # [severity, title, confidence, status]
    open_level = 0
    for line in _visible_lines(text):
        m = _FINDING_RE.match(line)
        if m:
            title = m.group(4)
            tag = _BRACKET_TAG_RE.search(title)
            blocks.append([(m.group(2) or m.group(3)).lower(), title,
                           tag.group(1).lower() if tag else None, None])
            open_level = len(m.group(1))
            continue
        h = _HEADING_RE.match(line)
        if h:
            if len(h.group(1)) <= open_level:
                open_level = 0
            continue
        if not open_level:
            continue
        cur = blocks[-1]
        conf = _CONF_LINE.match(line)
        if conf and cur[2] is None:
            tag = _TAG_RE.search(conf.group(1))
            cur[2] = tag.group(1).lower() if tag else None
            continue
        status = _STATUS_LINE.match(line)
        if status and cur[3] is None:
            cur[3] = _status(status.group(1))
    for sev, title, conf, _status_ in blocks:
        if conf is None:
            raise ReportError(
                f"finding {title!r} ({sev}) has no confidence tag; add "
                "'**Confidence:** VERIFIED|INFERRED|UNVERIFIED'")
    return [Finding(sev, conf, status or "New", title) for sev, title, conf, status in blocks]


# --- verdicts ---
def _open(findings: object) -> list[Finding]:
    """Findings that still count: everything not marked Fixed."""
    try:
        return [f for f in findings if not f.status.lower().startswith("fixed")]
    except Exception:
        return []


def derive_verdict(findings: object) -> str:
    """FAIL / PASS_WITH_FINDINGS / PASS from findings, ignoring Fixed ones.

    FAIL: a Critical/Major finding tagged VERIFIED or INFERRED.
    PASS_WITH_FINDINGS: any Minor, or a Critical/Major tagged UNVERIFIED (D11).
    PASS: otherwise. Input that is not a list of ``Finding`` yields PASS.
    """
    live = _open(findings)
    if any(f.severity in ("critical", "major") and f.confidence != "unverified"
           for f in live):
        return "FAIL"
    if any(f.severity in ("critical", "major", "minor") for f in live):
        return "PASS_WITH_FINDINGS"
    return "PASS"


def count(findings: object) -> dict[str, dict[str, int]]:
    """``counts[severity][confidence]`` over non-Fixed findings; every key present."""
    counts = {s: {c: 0 for c in CONFIDENCES} for s in SEVERITIES}
    for f in _open(findings):
        if f.severity in counts and f.confidence in counts[f.severity]:
            counts[f.severity][f.confidence] += 1
    return counts


def unverified_blockers(findings: object) -> int:
    """Number of non-Fixed Critical/Major findings tagged UNVERIFIED (D11)."""
    return sum(1 for f in _open(findings)
               if f.severity in ("critical", "major") and f.confidence == "unverified")


def verify_integrity(rec: object) -> str | None:
    """A reason string when the record's report is missing or disagrees; else None."""
    try:
        path = Path(str(rec.get("report_path", "")))
        if not path.is_file():
            return f"report {path} is missing"
        header = parse_report_header(path.read_text(encoding="utf-8", errors="replace"))
        for key, field in (("commit", "sha"), ("tree", "tree"), ("verdict", "verdict")):
            want = str(rec.get(field, "")).lower()
            got = (header[key] or "").lower()
            if got != want:
                return f"report {key} {header[key]!r} does not match record {rec.get(field)!r}"
        return None
    except Exception as exc:
        return f"cannot check report: {exc!r}"


# --- overrides ---
def append_override(store: object, entry: object) -> bool:
    """Append ``entry`` as one JSON line to ``<store>/overrides.log``. Never raises."""
    try:
        body = entry if isinstance(entry, dict) else {"entry": entry}
        line = json.dumps({"ts": time.time(), **body}, ensure_ascii=False)
        log = Path(str(store)) / "overrides.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return True
    except (OSError, TypeError, ValueError) as exc:
        print(f"qa_verdict_store: cannot log override: {exc!r}", file=sys.stderr)
        return False
