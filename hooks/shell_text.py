"""Policy-free shell-text helpers for the PR command parser: strip heredocs and
here-strings, join line continuations, mark subshell scopes, find the real command
word past wrappers and shell keywords, and follow ``cd``. Knows nothing about PRs or
``gh``; that lives in ``pr_command_parse``. Segment splitting itself lives in
``shell_write_targets``. Stdlib only.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import PurePosixPath

from shell_write_targets import _WRAPPERS  # noqa: E402

_DURATION = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")
_PS_HERESTRING = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.DOTALL)
_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(/|$)")
# Prefilter widening: drop `\<newline>` (bash) and backtick-newline (PowerShell) so a
# command split over lines still reads as one.
CONTINUATION = re.compile(r"[\\`]\r?\n")
_NEWLINE = re.compile(r"\r?\n")
# Scope markers `mark_scopes` puts between segments; `\x01` is stripped from the
# command first, so user text cannot forge one.
SCOPE_OPEN = "\x01SCOPE_OPEN"
SCOPE_CLOSE = "\x01SCOPE_CLOSE"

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
INERT = frozenset({"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "man",
                   "which", "whereis", "type", "help"})
# Commands that run their arguments as shell text or as a command line.
RUNNERS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish", "eval", "xargs",
                     "pwsh", "powershell", "cmd", "su", "watch", "ssh", "parallel",
                     "invoke-expression", "iex", "invoke-command", "icm"})
CD_BASH = frozenset({"cd", "pushd", "popd"})
CD_PS = frozenset({"cd", "pushd", "popd", "chdir", "sl", "set-location", "push-location",
                   "pop-location"})
_PUSH = frozenset({"pushd", "push-location"})
_POP = frozenset({"popd", "pop-location"})
# The working directory when the command moves it somewhere that cannot be read from
# the text (`cd "$VAR"`, `cd -`, an untracked `popd`). Never a real path: callers must
# check for it before handing a cwd to git or the filesystem.
UNKNOWN_CWD = "\x01UNKNOWN_CWD"
_STACK_ARG = re.compile(r"^[+-]\d+$")


def prog(word: str) -> str:
    """Lower-cased program name of a command word: no directory, no ``.exe``."""
    name = PurePosixPath(word.replace("\\", "/")).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def command_word(words: list[str]) -> int:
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


def strip_heredocs(command: str, powershell: bool) -> str:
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


def join_continuations(command: str, powershell: bool) -> str:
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


def mark_scopes(command: str) -> str:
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
            out.append(f";{SCOPE_OPEN};")
        elif ch == ")":
            out.append(f";{SCOPE_CLOSE};")
        elif ch == "`":
            out.append(f";{SCOPE_CLOSE if in_tick else SCOPE_OPEN};")
            in_tick = not in_tick
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _resolve(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> tuple[str, bool]:
    """``(new_cwd, moved)``; ``moved`` is False when the target is not a directory."""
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
    # A bare `cd` goes to the home folder, which the text does not name.
    if not target:
        return UNKNOWN_CWD, True
    # `cd -` is $OLDPWD; `$VAR`, `$(...)` and backticks are decided by the shell.
    if target == "-" or "$" in target or "`" in target:
        return UNKNOWN_CWD, True
    target = os.path.expanduser(target)
    if os.name == "nt":
        target = _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", target)
    if cwd == UNKNOWN_CWD:  # only an absolute path can resolve it again
        if not (os.path.isabs(target) or target.startswith("/")):
            return cwd, True
        new = os.path.normpath(target)
    else:
        new = os.path.normpath(os.path.join(cwd, target))
    # A failed `cd` leaves the shell where it was, and a `;` chain runs on regardless.
    return (new, True) if os.path.isdir(new) else (cwd, False)


def chdir(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> str:
    """The cwd after ``cd args``. A bare ``cd``, and a target that cannot be read from
    the text, give ``UNKNOWN_CWD``."""
    return _resolve(cwd, event_cwd, args, powershell)[0]


def track_dir(name: str, cwd: str, stack: list[str], event_cwd: str, args: list[str],
              powershell: bool) -> str:
    """The cwd after a ``cd`` / ``pushd`` / ``popd`` (or PowerShell equivalent).
    ``stack`` is the directory stack of the current scope, updated in place."""
    if name in _POP:
        # `popd +1`, `popd -n`: not followed. An empty stack is the unseen part of
        # the session's own stack.
        return stack.pop() if stack and not args else UNKNOWN_CWD
    if name not in _PUSH:
        return chdir(cwd, event_cwd, args, powershell)
    if any(_STACK_ARG.match(a) for a in args):  # `pushd +1` rotates the stack
        return UNKNOWN_CWD
    if not args:  # bare `pushd` swaps the top of the stack with the cwd
        if stack:
            stack[-1], cwd = cwd, stack[-1]
        return cwd
    new, moved = _resolve(cwd, event_cwd, args, powershell)
    if moved:  # a failed pushd pushes nothing
        stack.append(cwd)
        return new
    return cwd


def native_path(path: str) -> str:
    """On Windows, turn Git Bash spellings into native paths: ``/c/x`` -> ``C:/x`` and
    ``/tmp/x`` -> the temp directory (what Git Bash mounts there). No spawn."""
    if os.name != "nt":
        return path
    if path == "/tmp" or path.startswith("/tmp/"):
        return tempfile.gettempdir() + path[4:]
    return _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", path)
