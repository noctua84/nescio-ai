"""Pure parsing layer for the PR QA gate: decide whether a tool call opens a pull
request, and extract what the gate needs to evaluate it (cwd, head, base, body
text, draft flag). Knows nothing about verdicts or policy; that lives in the gate.

Two entry points:

* ``is_candidate(event)`` runs on every Bash/PowerShell call machine-wide. It is
  one precompiled regex search, never raises, and returns False on anything odd.
* ``parse(event)`` returns one ``PrRequest`` per PR creation found: ``gh pr
  create``, ``gh api .../pulls`` as a POST, or the GitHub MCP
  ``create_pull_request`` tool. ``[]`` means no PR is being created (including
  ``gh pr create --help``). ``ParseError`` is raised only when the text matches
  the ``gh pr create`` fallback regex but its structure could not be read (the
  gate then fails closed, decision D5). Any other exception propagates.

``PrRequest.body_file_text`` holds the text of ``--body-file`` for gh, and the
``body`` argument for MCP, so the gate can run ``find_override`` on it either way.
The only I/O is reading ``--body-file``. Stdlib only.
"""
from __future__ import annotations

import os
import re
import shlex
import tempfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from shell_write_targets import _WRAPPERS, _split_segments  # noqa: E402

KIND_GH_PR = "gh_pr_create"
KIND_GH_API = "gh_api"
KIND_MCP = "mcp"
KIND_UNPARSED = "unparsed"

_SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
# `gh [global flags] pr create|new` (`new` is gh's alias). The gh word may be quoted
# (`"gh" pr create`) and `-R o/r` may sit before `pr`.
_PR_CREATE_TEXT = (r"gh(?:\.exe)?['\"]?\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*pr\s+(?:create|new)\b")
_WORD_START = r"(?:^|[\s;&|(`'\"/\\])"
_PR_CREATE = re.compile(_WORD_START + _PR_CREATE_TEXT, re.IGNORECASE)
_CANDIDATE = re.compile(
    _WORD_START + r"(?:" + _PR_CREATE_TEXT + r"|gh(?:\.exe)?\s+api\b[^\n]*\bpulls\b)",
    re.IGNORECASE,
)
_MCP_TOOL = re.compile(r"^mcp__.+__create_pull_request$")
# Decision D5: the only text that justifies ParseError.
_FALLBACK = _PR_CREATE
_PULLS_ENDPOINT = re.compile(r"(^|/)pulls/?$")
# The marker counts only as the first text on a line, or as the start of an inline
# `--body "..."` / `-b '...'` value (optionally via `$(echo ...)`): never mid-prose.
# Up to three leading spaces is paragraph text in Markdown; four or more, or a tab,
# starts an indented code block, which is documentation like a fenced one.
_OVERRIDE = re.compile(
    r"""(?:^ {0,3}|(?:--body|-b)(?:=|[ \t]+)["']?(?:\$\([ \t]*(?:echo|printf)[ \t]+["']?)?)"""
    r"QA-Override:[ \t]*([^\r\n]*)"
)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_OVERRIDE_TAIL = re.compile(r"""(?:[\s"')]|\bEOF)+$""")
_DURATION = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")
_PS_HERESTRING = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.DOTALL)
_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(/|$)")
_BODY_FILE_CAP = 2_000_000
# Prefilter widening: drop `\<newline>` (bash) and backtick-newline (PowerShell) so a
# command split over lines still reads as one.
_CONTINUATION = re.compile(r"[\\`]\r?\n")
_NEWLINE = re.compile(r"\r?\n")
# Scope markers `_mark_scopes` puts between segments; `\x01` is stripped from the
# command first, so user text cannot forge one.
_SCOPE_OPEN = "\x01SCOPE_OPEN"
_SCOPE_CLOSE = "\x01SCOPE_CLOSE"

# Words that may precede the command word at the start of a segment.
_SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "do", "while", "until",
                             "!", "{", "("})
_ALL_WRAPPERS = _WRAPPERS | {"timeout", "ionice", "stdbuf", "setsid"}
# Wrapper flags that consume the next word as their value.
_WRAPPER_VALUE_FLAGS = {
    "nice": frozenset({"-n", "--adjustment"}),
    "env": frozenset({"-u", "--unset", "-C", "--chdir", "-S"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "sudo": frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U"}),
    "ionice": frozenset({"-c", "-n", "-p"}),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
}
# Commands that only print or search their arguments: `gh pr create` among their
# words is text, not a command.
_INERT = frozenset({"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "man",
                    "which", "whereis", "type", "help"})
# Commands that run their arguments as shell text or as a command line.
_RUNNERS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish", "eval", "xargs",
                      "pwsh", "powershell", "cmd", "su", "watch", "ssh", "parallel",
                      "invoke-expression", "iex", "invoke-command", "icm"})
_CD_BASH = frozenset({"cd", "pushd"})
_CD_PS = frozenset({"cd", "pushd", "chdir", "sl", "set-location", "push-location"})
# `gh pr create` flags that take a value (consumed so a value is never read as a flag).
_PR_VALUE_FLAGS = frozenset({
    "--assignee", "-a", "--base", "-B", "--body", "-b", "--body-file", "-F",
    "--head", "-H", "--label", "-l", "--milestone", "-m", "--project", "-p",
    "--recover", "--reviewer", "-r", "--template", "-T", "--title", "-t",
    "--repo", "-R",
})
_API_VALUE_FLAGS = frozenset({
    "-X", "--method", "-f", "-F", "--field", "--raw-field", "--input", "-H",
    "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache",
    "-p", "--preview",
})
_API_FIELD_FLAGS = frozenset({"-f", "-F", "--field", "--raw-field"})


class ParseError(Exception):
    """A PR creation was positively identified but its structure is unreadable."""


@dataclass(frozen=True)
class PrRequest:
    kind: str
    cwd: str
    head: str | None = None
    base: str | None = None
    body_file_text: str | None = None
    draft: bool = False


def is_candidate(event: dict) -> bool:
    """Cheap prefilter: one regex search, never raises."""
    try:
        name = event.get("tool_name")
        if name in _SHELL_TOOLS:
            cmd = (event.get("tool_input") or {}).get("command")
            return (isinstance(cmd, str)
                    and _CANDIDATE.search(_CONTINUATION.sub("", cmd)) is not None)
        return isinstance(name, str) and _MCP_TOOL.match(name) is not None
    except Exception:
        return False


def find_override(text: str | None) -> str | None:
    """Reason from the first ``QA-Override:`` line, or None. May be empty or short.

    Only a line that starts with the marker counts (up to three leading spaces, no
    tab), or an inline ``--body "..."`` value that does. A mention inside prose,
    backticks, a fenced code block or an indented code block (four or more leading
    spaces, or a tab) is documentation, not an override.
    """
    if not text:
        return None
    fence = ""
    for line in _LINE_BREAK.split(text):
        f = _FENCE.match(line)
        if f:
            if not fence:
                fence = f.group(1)
            elif f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence):
                fence = ""
            continue
        if fence:
            continue
        m = _OVERRIDE.search(line)
        if m:
            return _OVERRIDE_TAIL.sub("", m.group(1)).strip()
    return None


def parse(event: dict) -> list[PrRequest]:
    name = event.get("tool_name")
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if isinstance(name, str) and _MCP_TOOL.match(name):
        return [_mcp_request(tool_input, cwd)]
    if name in _SHELL_TOOLS:
        command = tool_input.get("command")
        if isinstance(command, str):
            return _scan(command, cwd, powershell=(name == "PowerShell"))
    return []


# --- helpers -----------------------------------------------------------------

def _bare(head: str | None) -> str | None:
    """Drop an ``owner:`` prefix from a head ref."""
    if not head:
        return None
    return head.split(":", 1)[-1] or None


def _mcp_request(args: dict, cwd: str) -> PrRequest:
    def text(key: str) -> str | None:
        v = args.get(key)
        return v if isinstance(v, str) and v else None
    return PrRequest(
        kind=KIND_MCP, cwd=cwd, head=_bare(text("head")), base=text("base"),
        body_file_text=text("body"), draft=args.get("draft") is True,
    )


def _prog(word: str) -> str:
    """Lower-cased program name of a command word: no directory, no ``.exe``."""
    name = PurePosixPath(word.replace("\\", "/")).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def _command_word(words: list[str]) -> int:
    """Index of the real command word: past ``VAR=x`` prefixes, shell keywords
    (``if``, ``then``, ``!``...) and wrappers with their flags and values."""
    i, wrapper = 0, None
    while i < len(words):
        w = words[i]
        if w in _SHELL_KEYWORDS:
            i, wrapper = i + 1, None
        elif _ENV_ASSIGN.match(w):
            i += 1
        elif PurePosixPath(w.replace("\\", "/")).name.lower() in _ALL_WRAPPERS:
            i, wrapper = i + 1, PurePosixPath(w.replace("\\", "/")).name.lower()
        elif wrapper and w.startswith("-") and len(w) > 1:
            takes_value = w in _WRAPPER_VALUE_FLAGS.get(wrapper, ())
            i += 2 if takes_value and i + 1 < len(words) else 1
        elif wrapper == "timeout" and _DURATION.match(w):
            i, wrapper = i + 1, None
        else:
            break
    return i


def _strip_heredocs(command: str, powershell: bool) -> str:
    """Blank out heredoc / here-string bodies, which are free text and would
    otherwise unbalance quotes (an apostrophe in a PR body). A heredoc with no
    terminator line is left alone."""
    if powershell:
        return _PS_HERESTRING.sub("''", command)
    out, pos = [], 0
    while True:
        m = _HEREDOC.search(command, pos)
        if not m:
            break
        eol = command.find("\n", m.end())
        if eol < 0:
            break
        delim = re.compile(re.escape(m.group(2)) + r"[\s)\"']*$")
        idx, end = eol + 1, -1
        while idx <= len(command):
            nl = command.find("\n", idx)
            line_end = len(command) if nl < 0 else nl
            if delim.fullmatch(command[idx:line_end].strip()):
                end = line_end
                break
            if nl < 0:
                break
            idx = nl + 1
        if end < 0:
            pos = m.end()
            continue
        out.append(command[pos:eol])
        pos = end
    out.append(command[pos:])
    return "".join(out)


def _join_continuations(command: str, powershell: bool) -> str:
    """Remove line continuations (bash ``\\<newline>``, PowerShell backtick-newline,
    ``\\r\\n`` too) outside single quotes, as the shell does, so ``gh \\<nl> pr
    create`` reads as one command. Dropped, not spaced: ``g\\<nl>h`` is ``gh``."""
    esc = "`" if powershell else "\\"
    if esc not in command:
        return command
    out: list[str] = []
    quote = ""
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == esc and quote != "'" and i + 1 < n:
            m = _NEWLINE.match(command, i + 1)
            if m:
                i = m.end()
            else:
                out.append(ch + command[i + 1])
                i += 2
            continue
        if ch in "'\"":
            quote = "" if quote == ch else (quote or ch)
        out.append(ch)
        i += 1
    return "".join(out)


def _mark_scopes(command: str) -> str:
    """Bash only. ``_split_segments`` drops ``(``, ``)`` and backticks, which hides
    where a subshell or command substitution ends. Put a marker segment in their
    place so ``_scan`` can restore the cwd at the close. Quote handling matches the
    splitter, so a paren inside quotes is left alone."""
    out: list[str] = []
    quote = ""
    in_tick = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if quote:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(command[i + 1])
                i += 1
            elif ch == quote:
                quote = ""
        elif ch == "\\" and i + 1 < n:
            out.append(ch + command[i + 1])
            i += 1
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        elif ch == "(":
            out.append(f";{_SCOPE_OPEN};")
        elif ch == ")":
            out.append(f";{_SCOPE_CLOSE};")
        elif ch == "`":
            out.append(f";{_SCOPE_CLOSE if in_tick else _SCOPE_OPEN};")
            in_tick = not in_tick
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _chdir(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> str:
    target = None
    i = 0
    while i < len(args):
        a = args[i]
        if powershell and a.lower() in ("-path", "-literalpath") and i + 1 < len(args):
            target = args[i + 1]
            break
        if a == "-" or not a.startswith("-"):
            target = a
            break
        i += 1
    if not target or target == "-" or "$" in target:
        return event_cwd
    target = os.path.expanduser(target)
    if os.name == "nt":
        target = _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", target)
    new = os.path.normpath(os.path.join(cwd, target))
    # A failed `cd` leaves the shell where it was, and a `;` chain runs on regardless.
    return new if os.path.isdir(new) else cwd


def _scan(command: str, event_cwd: str, *, powershell: bool) -> list[PrRequest]:
    text = _strip_heredocs(command, powershell)
    text = _join_continuations(text, powershell).replace("\x01", "")
    if not powershell:
        text = _mark_scopes(text)
    segments = _split_segments(text, powershell=powershell)
    if segments is None:
        if _FALLBACK.search(_join_continuations(command, powershell)):
            raise ParseError("unbalanced quotes in a command that creates a PR")
        return []
    cwd, found = event_cwd, []
    cd_names = _CD_PS if powershell else _CD_BASH
    scopes: list[str] = []  # cwd saved at each open paren / backtick
    for seg in segments:
        marker = seg.strip()
        if marker == _SCOPE_OPEN:
            scopes.append(cwd)
            continue
        if marker == _SCOPE_CLOSE:
            if scopes:  # a stray `)` (a `case` pattern) has nothing to restore
                cwd = scopes.pop()
            continue
        try:
            # Read backslashes before ordinary characters as path separators.
            words = shlex.split(re.sub(r"\\(?=[A-Za-z0-9._-])", "/", seg), posix=True)
        except ValueError:
            if _FALLBACK.search(seg):
                raise ParseError("unreadable segment in a command that creates a PR")
            continue
        idx = _command_word(words)
        if idx >= len(words):
            continue
        cmd = PurePosixPath(words[idx].replace("\\", "/")).name.lower()
        args = words[idx + 1:]
        if cmd in cd_names:
            cwd = _chdir(cwd, event_cwd, args, powershell)
        elif cmd in ("gh", "gh.exe"):
            req = _gh(args, cwd)
            if req is not None:
                found.append(req)
        elif _hides_pr_create(words, idx):
            # Backstop: the words say a PR is created but the shape was not understood.
            found.append(PrRequest(KIND_UNPARSED, cwd))
    return found


def _hides_pr_create(words: list[str], idx: int) -> bool:
    """True when a segment whose command word is not gh still reads as
    ``gh [flags] pr create|new`` (an unknown wrapper, ``xargs``, ``bash -c``...)."""
    if _prog(words[idx]) in _INERT:
        return False
    for n, w in enumerate(words):
        if w.startswith("#"):  # the rest of the line is a comment
            words = words[:n]
            break
    runner = _prog(words[idx]) in _RUNNERS if idx < len(words) else False
    for g, w in enumerate(words):
        if _prog(w) == "gh":
            j = g + 1
            while j < len(words) and words[j].startswith("-"):
                j += 2 if words[j] in ("-R", "--repo") else 1
            if (j + 1 < len(words) and words[j].lower() == "pr"
                    and words[j + 1].lower() in ("create", "new")):
                return True
        elif runner and g > idx and _PR_CREATE.search(w):
            return True
    return False


def _gh(args: list[str], cwd: str) -> PrRequest | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-R", "--repo") else 1
    rest = [a.lower() for a in args[i:i + 2]]
    if rest[:1] == ["api"]:
        return _gh_api(args[i + 1:], cwd)
    if rest in (["pr", "create"], ["pr", "new"]):
        return _gh_pr_create(args[i + 2:], cwd)
    return None


def _native_path(path: str) -> str:
    """On Windows, turn Git Bash spellings into native paths: ``/c/x`` -> ``C:/x`` and
    ``/tmp/x`` -> the temp directory (what Git Bash mounts there). No spawn."""
    if os.name != "nt":
        return path
    if path == "/tmp" or path.startswith("/tmp/"):
        return tempfile.gettempdir() + path[4:]
    return _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", path)


def _read_body_file(path: str, cwd: str) -> str | None:
    if path == "-":
        return None
    try:
        full = os.path.join(cwd, _native_path(os.path.expanduser(path)))
        with open(full, encoding="utf-8", errors="replace") as fh:
            return fh.read(_BODY_FILE_CAP)
    except (OSError, ValueError):
        return None


def _gh_pr_create(args: list[str], cwd: str) -> PrRequest | None:
    head = base = body_file = None
    draft = False
    i = 0
    while i < len(args):
        tok = args[i]
        i += 1
        if tok in ("--help", "-h"):
            return None
        name = val = None
        if tok in ("--draft", "-d"):
            draft = True
            continue
        if tok.startswith("--") and "=" in tok:
            name, val = tok.split("=", 1)
        elif tok in _PR_VALUE_FLAGS:
            name = tok
            if i < len(args):
                val = args[i]
                i += 1
        elif len(tok) > 2 and tok[0] == "-" and tok[1] in "HBF":
            name, val = tok[:2], tok[2:]
        if name == "--draft":
            draft = val.lower() != "false"
        elif val is None:
            continue
        elif name in ("--head", "-H"):
            head = _bare(val)
        elif name in ("--base", "-B"):
            base = val or None
        elif name in ("--body-file", "-F"):
            body_file = val
    text = _read_body_file(body_file, cwd) if body_file else None
    return PrRequest(KIND_GH_PR, cwd, head, base, text, draft)


def _gh_api(args: list[str], cwd: str) -> PrRequest | None:
    endpoint = method = None
    fields: dict[str, str] = {}
    has_body = False
    i = 0
    while i < len(args):
        tok = args[i]
        i += 1
        name = val = None
        if tok.startswith("--") and "=" in tok:
            name, val = tok.split("=", 1)
        elif tok in _API_VALUE_FLAGS:
            name = tok
            if i < len(args):
                val = args[i]
                i += 1
        elif tok.startswith("-"):
            continue
        elif endpoint is None:
            endpoint = tok
            continue
        if name in ("-X", "--method") and val:
            method = val.upper()
        elif name in _API_FIELD_FLAGS and val is not None:
            has_body = True
            key, _, value = val.partition("=")
            fields[key] = value
        elif name == "--input":
            has_body = True
    if endpoint is None or not _PULLS_ENDPOINT.search(endpoint):
        return None
    if not (method == "POST" or (method is None and has_body)):
        return None
    draft = fields.get("draft", "").lower() == "true"
    return PrRequest(KIND_GH_API, cwd, _bare(fields.get("head")), fields.get("base") or None,
                     None, draft)
