"""Guard: no roster name may contain another roster name as a ``\\b`` token.

The theme script rewrites agent names with ``\\b``-delimited regexes, and ``-``
is a non-word character, so ``\\breviewer\\b`` also matches inside a name such as
``ui-reviewer``. Applying the philosophers theme would then rewrite that name to
``ui-pyrrho`` in prose while its file and frontmatter stay put — a silently
broken agent. The one sanctioned case is the builder's cost tiers
(``TIERED_AGENTS``): ``builder-simple`` contains ``builder`` by design, and
``_crew_common.renamed_agents`` renames those files to match.

The check is a plain function over a list so it can be exercised on a list the
real roster does not contain, proving it bites.
"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from _crew_common import (  # noqa: E402
    FUNCTIONAL_ROSTER,
    TIERED_AGENTS,
    expected_roster,
    themed_name,
)


def name_collisions(names, allowed=frozenset()):
    """Every ``(outer, inner)`` where ``inner`` is a ``\\b``-delimited token of
    ``outer``, minus the pairs in ``allowed``. Sorted, so failures are stable.
    """
    pool = sorted(set(names))
    hits = []
    for outer in pool:
        for inner in pool:
            if inner == outer or (outer, inner) in allowed:
                continue
            if re.search(rf"\b{re.escape(inner)}\b", outer):
                hits.append((outer, inner))
    return hits


def tier_exemptions(theme="functional"):
    """The sanctioned pairs: each tier variant may contain its base name."""
    return frozenset(
        (themed_name(tier, theme), themed_name(tier.partition("-")[0], theme))
        for tier in TIERED_AGENTS
    )


class NameCollisionGuardTest(unittest.TestCase):
    def test_functional_roster_has_no_collisions_beyond_the_tiers(self):
        self.assertEqual(name_collisions(FUNCTIONAL_ROSTER, tier_exemptions()), [])

    def test_philosophers_roster_has_no_collisions_beyond_the_tiers(self):
        theme = "philosophers"
        self.assertEqual(
            name_collisions(expected_roster(theme), tier_exemptions(theme)), [])

    def test_exemptions_are_exactly_the_collisions_the_real_roster_has(self):
        # Without the exemption the detector must find the tier pairs — and
        # nothing else. Guards against a regex that never matches anything.
        self.assertEqual(set(name_collisions(FUNCTIONAL_ROSTER)), set(tier_exemptions()))
        self.assertTrue(tier_exemptions())

    def test_guard_fails_on_a_name_containing_another_after_a_hyphen(self):
        roster = ["builder", "reviewer", "ui-reviewer"]
        self.assertEqual(name_collisions(roster, tier_exemptions()),
                         [("ui-reviewer", "reviewer")])

    def test_guard_fails_when_ui_reviewer_joins_the_real_roster(self):
        roster = set(FUNCTIONAL_ROSTER) | {"ui-reviewer"}
        self.assertIn(("ui-reviewer", "reviewer"),
                      name_collisions(roster, tier_exemptions()))

    def test_exemption_covers_only_the_declared_tiers(self):
        roster = ["builder", "builder-simple", "builder-turbo"]
        self.assertEqual(name_collisions(roster, tier_exemptions()),
                         [("builder-turbo", "builder")])

    def test_a_plain_substring_is_not_a_token_collision(self):
        # `view` sits inside `reviewer` but not on a word boundary.
        self.assertEqual(name_collisions(["view", "reviewer"]), [])


if __name__ == "__main__":
    unittest.main()
