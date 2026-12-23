"""What may enter the learning trail from a Stop event.

Secret redaction, preview truncation, and the typed extraction of `model` and
`context_window_size`. Split out of `record_stop` so the rules for what is safe
to persist live apart from the append/prune machinery.
"""

from __future__ import annotations

import re

PREVIEW_MAX = 500

# Secret shapes that must never be written to the trail. A hit on ANY of these
# blanks the whole preview rather than trying to surgically mask — cheaper and
# safer than partial redaction.
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),               # OpenAI-style hyphen keys
    re.compile(r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{10,}"),  # Stripe/underscore keys
    re.compile(r"gh[oprsu]_[A-Za-z0-9]{20,}"),          # GitHub gho_/ghp_/ghr_/ghs_/ghu_
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),        # GitHub fine-grained PATs
    re.compile(r"AKIA[0-9A-Z]{16}"),                    # AWS access key IDs
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),              # Google API keys
    re.compile(r"npm_[A-Za-z0-9]{20,}"),                # npm tokens
    re.compile(r"xox[baprscd]-[A-Za-z0-9-]{10,}"),      # Slack tokens
    re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),  # JWTs
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),  # PEM private key blocks
    re.compile(r"https?://[^/\s:@]+:[^/\s:@]+@"),       # URL-embedded credentials
)


def redact(text: str) -> str:
    """Blank the whole preview if any secret pattern matches, else return as-is."""
    for pat in SECRET_PATTERNS:
        if pat.search(text):
            return "[redacted]"
    return text


def message_preview(message: str) -> str:
    """Collapse to one line, redact secrets, then truncate to PREVIEW_MAX chars.

    Redaction runs on the full collapsed text *before* truncation so that a
    secret straddling the PREVIEW_MAX boundary — whose identifying prefix would
    otherwise be severed by an earlier truncation — is still caught.
    """
    collapsed = " ".join(str(message).split())
    return redact(collapsed)[:PREVIEW_MAX]


def _model_id(event: dict) -> str | None:
    """The model id the turn ran on, or None when absent or malformed.

    Claude Code may pass `model` as a plain string or as an object carrying an
    `id`; both shapes are accepted. Anything else degrades to None.
    """
    model = event.get("model")
    if isinstance(model, str):
        return model
    if isinstance(model, dict):
        model_id = model.get("id")
        if isinstance(model_id, str):
            return model_id
    return None


def _context_window_size(event: dict) -> int | None:
    """The context window size in tokens, or None when absent or malformed.

    Only a true int counts: `bool` is a subclass of `int` in Python, and a string
    or float is not a size, so all of those degrade to None.
    """
    context_window = event.get("context_window")
    if not isinstance(context_window, dict):
        return None
    size = context_window.get("context_window_size")
    if isinstance(size, int) and not isinstance(size, bool):
        return size
    return None
