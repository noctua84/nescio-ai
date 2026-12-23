---
kind: architecture
origin: PR 295
date: 2026-12-23
---
**What it is:** This repo's convention for `.github/workflows/tests.yml` is to keep job-level `run:` steps as thin one-line invocations of a Python script under `scripts/`, with the actual decision logic living in a pure, unit-tested module (e.g. `check_roadmap_drift.py`, `ci_main_health_protocol.py`). PR 295 followed that convention for its `main-health` job but not for its `codex-mirror` job, which instead wrote a ~130-line bash state machine (commit-walk safety check, exit-code dispatch, idempotent force-push/PR lifecycle) directly inline in the YAML, leaving it with zero test coverage.
**Signal to watch:** A new or modified job in `tests.yml` whose `run:` step is a multi-line bash block with conditionals, loops, or more than a couple of sequential `gh`/`git` calls, rather than a single call into a `scripts/*.py` module with a matching `tests/test_*.py`.
**Where:** `.github/workflows/tests.yml` job bodies; the scripts they should delegate to live in `scripts/`, with tests in `tests/` or `docs_site/` per the existing split.
