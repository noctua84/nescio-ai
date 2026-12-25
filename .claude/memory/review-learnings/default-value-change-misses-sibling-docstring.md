---
kind: regression
origin: PR 301
date: 2026-12-24
---
**What it is:** When a PR changes a tuned, documented default/constant (e.g. `DEFAULT_TRIPWIRE`), a thorough author will grep for and update every doc, help-text, and generated-mirror reference to the literal old number -- but prose inside a *sibling* module's own docstring that describes the constant in words ("the production default of N is unchanged", "this repo's case has only the placeholder") is easy to miss, because grepping for the old digits doesn't surface a sentence that no longer contains them at all once it's wrong, and because the staleness is semantic, not textual.
**Signal to watch:** A diff that changes a named default/threshold constant or a config file's declared override, where the same repo has other modules whose own top-of-file docstrings make present-tense claims about that constant's value or about a specific file's override state (e.g. "X's `## Architecture` section contains only the placeholder"). Check those claims are still true after the diff, not just the digits that got swept.
**Where:** `scripts/module_gate.py` (its docstring descriptions of `scripts/module_scan.py`'s `DEFAULT_TRIPWIRE` and of this repo's own `CLAUDE.md` content); more generally any module whose docstring narrates another module's or config file's current state rather than importing/deriving it.
