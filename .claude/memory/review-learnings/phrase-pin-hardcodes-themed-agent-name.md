---
kind: architecture
origin: PR 312
date: 2026-12-31
---
**What it is:** A new phrase-pin test in `tests/test_agent_definitions.py` that quotes charter prose mentioning another agent by its functional name (e.g. `` `critic` ``, `` `planner` ``) as a literal string breaks once an instance runs `apply_theme.py`, because the theme rewrites those cross-references in the charter files but a hardcoded literal in the test does not follow along.
**Signal to watch:** A new or edited test in `tests/test_agent_definitions.py` that embeds a backtick-quoted agent functional name inside an `assertIn`/`text.index` phrase, instead of building that part of the phrase through the file's own `_themed(name)` helper.
**Where:** `tests/test_agent_definitions.py` (the `_themed`/`_flat`/`_heading_section` helpers and any phrase-pin test class), `scripts/apply_theme.py`, `scripts/_crew_common.py` (`PAIRS`).
