"""Routing tables for the Agents and Skills pages -- data only.

This is where you route a new agent or skill: add its name to the bucket it
reads best under in ``AGENT_GROUPS`` / ``SKILL_GROUPS``. Nothing else here
executes; ``catalog_render.py`` consumes these tables and ``gen_catalog.py``
re-exports them, so ``gen_catalog.AGENT_GROUPS`` keeps working for the tests
and ``brand/``.

Kept separate from the renderers so the grouping rationale below and the
tables themselves change for editorial reasons without touching page-building
code, and so neither file crosses the module tripwire (400 lines at the time). No imports
beyond ``from __future__ import annotations``: nothing here needs the
top-level-import care the MkDocs hook loader demands elsewhere (see the comment
in ``gen_catalog.py``).
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# Grouping
#
# Explicit, hand-curated, and derived from reading the actual files -- an
# alphabetical dump of 50 entries is not scannable, and an invented taxonomy
# would be worse.
#
# Both tables are *routing tables*, and both are LENIENT: an entry with no
# definition on disk warns, and a definition no table routes warns and renders
# under UNGROUPED_TITLE ("Other"). Nothing here raises over grouping.
#
# THAT LENIENCE IS DELIBERATE, AND IT IS NOT THE OLD BUG. Do not "fix" it back
# to a build failure. An earlier revision made the agent side fatal in both
# directions; the effect was that adding an agent obliged the contributor to
# make an editorial judgement (pick a bucket) and commit a regenerated artefact,
# or be refused -- on a docs site that is presentation, not part of running the
# framework. A new agent nobody routed now appears under "Other" on a site that
# still deploys, which is strictly better than the failure that argument was
# aimed at: under the original defect (PR #90) six agents were routed nowhere
# and the page silently OMITTED them. Lenient-plus-visible was never what broke;
# what broke was a tracked artifact nobody regenerated. That is fixed elsewhere
# -- .github/workflows/docs.yml regenerates before `mkdocs build`, so the
# published page cannot go stale regardless of the committed copy.
#
# The strict promise still exists, it just is not enforced here. `AGENT_GROUPS`
# equals `agents/*.md` as a set, asserted by
# docs_site/test_gen_catalog.py::TestAgainstTheRealRepo, which runs in the
# non-required `docs-tests` CI job: maintainers see the drift, contributors are
# not gated by it.
# --------------------------------------------------------------------------

# Lifecycle order: coordinate -> discover -> plan and challenge -> build ->
# verify -> document. Documenting is last rather than folded into "Build"
# because only doc-researcher overlaps implementation (it runs as a parallel
# research track); doc-writer fires at delivery, once verification has settled
# what there actually is to describe. Putting the pair at the end keeps the
# column reading in the order a reader would meet these agents.
#
# `test-writer` sits in "Build", not "Verify": it authors the tests rather than
# auditing what was built. `qa-guard` is the one that audits, and it is a
# CODE_WRITER in scripts/_crew_common.py, so it stays in "Verify" beside
# `reviewer`.
#
# Every agent in agents/ should appear here exactly once. Nothing in this file
# enforces that -- see the leniency note above; the set equality is asserted by
# docs_site/test_gen_catalog.py instead.
AGENT_GROUPS: list[tuple[str, list[str]]] = [
    ("Coordinate", ["orchestrator"]),
    ("Discover", ["scout", "explore", "librarian", "vision"]),
    # `critic` before `advisor` is deliberate, and this order was reconciled TO
    # the crew diagram rather than the other way round. Two reasons, neither
    # visible from this list alone:
    #
    #   * `validator` and `critic` are the two challenge roles, and the diagram
    #     accents both. Drawn in this order their cards are adjacent; with
    #     `advisor` between them a plain card splits the pair, and the diagram's
    #     "Why three are highlighted" note -- which exists to explain exactly
    #     that grouping -- has to reach around it.
    #   * It is the real dispatch order. planner -> validator -> critic is the
    #     PLAN phase in sequence; `advisor` is consulted during ANALYZE, outside
    #     it, so it trails the three rather than interrupting them.
    #
    # Left alphabetical-looking on purpose is NOT what happened here: swapping
    # these two back to read `advisor, critic` reds
    # docs_site/test_site_roster.py::CrewRosterTest, which compares this table
    # against brand/make_diagrams.CREW_GROUPS in order.
    ("Plan and challenge", ["planner", "validator", "critic", "advisor"]),
    ("Build", ["builder", "builder-standard", "builder-simple", "test-writer"]),
    ("Verify", ["qa-guard", "ui-auditor", "reviewer"]),
    # `doc-writer`'s charter says it does not write code, so Build was the only
    # fit among the original five buckets and a poor one. Its own bucket keeps
    # the research -> write pair adjacent.
    ("Document", ["doc-researcher", "doc-writer"]),
]

SKILL_GROUPS: list[tuple[str, list[str]]] = [
    (
        "Security engineering",
        [
            "threat-model",
            "secure-design-spec",
            "secure-code-review",
            "security-architecture-review",
            "api-security-assessment",
            "zero-trust-design",
            "sdlc-security-gates",
        ],
    ),
    (
        "Risk and vulnerability management",
        [
            "risk-assessment",
            "risk-register",
            "vuln-assessment",
            "fix-security-vulnerabilities",
            "sbom",
        ],
    ),
    (
        "Detection and incident response",
        ["detection-rule", "incident-response-plan", "ir-playbook"],
    ),
    (
        "Compliance frameworks",
        [
            "compliance-gap-analysis",
            "iso27001-isms",
            "soc2-report",
            "pci-dss-assessment",
            "hipaa-assessment",
        ],
    ),
    (
        "AI and prompt engineering",
        [
            "llm-application-architecture",
            "rag-system-design",
            "agent-evaluation",
            "prompt-engineering-guide",
            "prompt-evaluation-harness",
            "prompt-testing-plan",
        ],
    ),
    (
        "Development workflow",
        [
            "code-navigation",
            "create-adr",
            "publish-adrs",
            "modular-design",
            "layered-api-design",
            "python-fastapi",
            "handle-pr-comments",
            "dependency-pr-ci-fix",
            "gh-milestones-projects",
            "repo-hygiene",
            "adopt-config",
        ],
    ),
]

UNGROUPED_TITLE = "Other"
