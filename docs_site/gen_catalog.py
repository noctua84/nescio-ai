#!/usr/bin/env python3
"""Generate the agent/skill/commands/lifecycle catalog pages for docs.nescio-ai.org.

Stdlib only. The repo is stdlib-only and the docs build must stay that way, so
the frontmatter parser below is the same fence-delimited, flat-scalar parser the
knowledge-wiki engine uses (``scripts/_wiki_common.py:split_frontmatter``) --
reimplemented locally rather than imported, because ``docs_site/`` sits off
``FRAMEWORK_PATHS`` and the docs build must not need ``scripts/`` on
``PYTHONPATH``. (The frontmatter parser itself now lives in
``catalog_core.py``, imported below -- this module still does not import
anything from ``scripts/``. ``gen_theme.py``, imported below for the theme
fragment appended to ``agents.md``, is the one deliberate exception -- see its
own docstring.)

Two ways to run it, both supported:

1. **Standalone**, as a workflow step immediately before ``mkdocs build``::

       python docs_site/gen_catalog.py

   This is what ``.github/workflows/docs.yml`` runs, so the published site is a
   fresh render whatever state the committed pages are in. Exits non-zero (and
   writes nothing) if the catalog cannot be generated faithfully. ``--check``
   regenerates in memory and fails on any drift from what is on disk, without
   writing.

2. **From a MkDocs hook**. This file is registered directly in the ``hooks:``
   list of ``docs_site/mkdocs.yml``; its :func:`on_pre_build` calls
   ``generate(check_only=True)``, so a build **verifies** the committed pages
   and refuses on drift rather than rewriting them. See that function for why
   the hook must not write.

   ``generate()`` returns ``{"agents": n, "skills": m}`` and raises
   :class:`CatalogError` on any problem, which fails the build. (It does not
   also report a ``"commands"`` count: see the comment on its return
   statement for why that count is kept out of the dict this function hands
   back, rather than added to it.)

The pages it writes -- ``docs/agents.md``, ``docs/skills.md``,
``docs/commands.md`` and ``docs/lifecycle.md`` -- are **generated
artefacts**. Do not hand-edit them; edit the frontmatter in ``agents/*.md`` /
``skills/*/SKILL.md`` / ``commands/*.md``, the grouping tables in
``catalog_groups.py``, or (for the lifecycle page) ``agents/orchestrator.md`` itself.

What raises, and what does not
------------------------------
Anything that would make the page *lie* raises :class:`CatalogError`: an
unparseable definition, a missing required frontmatter field, a skill directory
with no ``SKILL.md``, a count-guard mismatch. **Grouping never raises.** An
agent or skill that no table routes is rendered under ``UNGROUPED_TITLE`` with a
warning, and a routed name with nothing on disk warns too. The rationale is
recorded in full at the top of ``catalog_groups.py`` -- read it before making
either fatal.

Count-guard
-----------
After rendering, the number of item sections actually present in each page is
compared against the live directory listing (``agents/*.md`` and
``skills/*/SKILL.md``). A file that exists but never made it into the page fails
the build; a newly *added* agent or skill flows through both sides of the
comparison and is fine. There is no hardcoded 10 or 33 anywhere in this file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Shared primitives (path constants, CatalogError, frontmatter parsing, the
# Item/Catalog model, the source-link helper, ITEM_HEADING_RE and
# check_count) now live in catalog_core.py, one module lower, to break a
# would-be import cycle with the new gen_commands/gen_theme/gen_lifecycle
# renderers and to bring this file back under the module tripwire (400 lines at the time).
# Re-exported here so test_gen_catalog.py, test_site_content.py and brand/
# keep importing them from gen_catalog unchanged.
#
# MUST stay a top-level import: verified against mkdocs 1.6.1
# (mkdocs.config.config_options.Hooks._load_hook), the hook loader puts this
# file's directory on sys.path only *around* module exec and restores it
# afterward. A function-level `import catalog_core` would work when this file
# is run as a CLI (its directory is already on sys.path via the usual script
# rules) but fail when MkDocs loads it as a `hooks:` entry and calls
# on_pre_build after that window has closed.
from catalog_core import (  # noqa: F401 - re-exported for callers
    CatalogError,
    Catalog,
    DEFAULT_OUT_DIR,
    GENERATED_BANNER,
    ITEM_HEADING_RE,
    Item,
    REPO_BLOB_BASE,
    REPO_DIR,
    SITE_DIR,
    _parse_item,
    _scalar,
    _source_link,
    _unquote,
    check_count,
    generated_banner,
    split_frontmatter,
)

# Same top-level-import rule as the catalog_core import above, and for the same
# reason (mkdocs.config.config_options.Hooks._load_hook, mkdocs 1.6.1): this
# file is itself the registered hook, so by the time on_pre_build runs, a
# function-level import here would already be too late. gen_commands and
# gen_lifecycle are both stdlib-only, same as this module; gen_theme is the
# one exception that reaches into scripts/_crew_common (see its docstring for
# why that is deliberate and safe).
import gen_commands
import gen_lifecycle
import gen_theme

# The routing tables and the agent/skill page rendering live in
# catalog_groups.py and catalog_render.py (split out of this file to bring it
# back under the module tripwire, then 400 lines). Re-exported here so
# test_gen_catalog.py, test_site_roster.py and brand/ keep using
# gen_catalog.AGENT_GROUPS, gen_catalog.render_agents and so on.
#
# Same top-level-import rule as the catalog_core import above, and for the same
# reason (mkdocs.config.config_options.Hooks._load_hook, mkdocs 1.6.1).
from catalog_groups import (  # noqa: F401 - re-exported for callers
    AGENT_GROUPS,
    SKILL_GROUPS,
    UNGROUPED_TITLE,
)
from catalog_render import (  # noqa: F401 - re-exported for callers
    _agent_meta,
    _at_a_glance,
    _group,
    _skill_meta,
    _split_tool_list,
    render_agents,
    render_skills,
)


# --------------------------------------------------------------------------
# Discovery
#
# Both discovery functions walk the *live directory listing*. A directory that
# exists but has no parseable definition is an error, never a silent skip.
# --------------------------------------------------------------------------


def agent_paths(repo_dir: Path) -> list[Path]:
    """Live listing of agent definitions -- the count-guard's expectation."""
    return sorted((repo_dir / "agents").glob("*.md"))


def skill_paths(repo_dir: Path) -> list[Path]:
    """Live listing of skill definitions -- the count-guard's expectation."""
    return sorted(repo_dir.glob("skills/*/SKILL.md"))


def discover_agents(repo_dir: Path) -> Catalog:
    agents_dir = repo_dir / "agents"
    if not agents_dir.is_dir():
        raise CatalogError(f"{agents_dir} does not exist")
    items: list[Item] = []
    warnings: list[str] = []
    for path in agent_paths(repo_dir):
        item, warns = _parse_item(path, repo_dir, expected_name=path.stem)
        items.append(item)
        warnings.extend(warns)
    if not items:
        raise CatalogError(f"no agent definitions found under {agents_dir}")
    return Catalog(items, warnings)


def discover_skills(repo_dir: Path) -> Catalog:
    skills_dir = repo_dir / "skills"
    if not skills_dir.is_dir():
        raise CatalogError(f"{skills_dir} does not exist")
    items: list[Item] = []
    warnings: list[str] = []
    for directory in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        if directory.name.startswith("."):
            continue
        skill_file = directory / "SKILL.md"
        if not skill_file.is_file():
            # Deliberately fatal: a skill directory whose SKILL.md has gone
            # missing is exactly the "silently dropped file" the guard exists
            # to catch. Remove the whole directory to retire a skill.
            raise CatalogError(
                f"skills/{directory.name}/: directory exists but has no SKILL.md"
            )
        item, warns = _parse_item(skill_file, repo_dir, expected_name=directory.name)
        items.append(item)
        warnings.extend(warns)
    if not items:
        raise CatalogError(f"no skill definitions found under {skills_dir}")
    return Catalog(items, warnings)



# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------


def build_pages(repo_dir: Path = REPO_DIR) -> tuple[dict[str, str], list[str]]:
    """Render all four pages in memory. Returns ({filename: text}, warnings).

    Every generated page *body* honours ``repo_dir`` -- that parameter exists
    so ``test_gen_catalog.py`` can point this function at a small synthetic
    fixture tree instead of the real repo, and the real CLI and the MkDocs
    hook run it against ``REPO_DIR`` by default. The one exception is the
    theme fragment appended to ``agents.md``: it is deliberately
    repo-invariant and reads ``scripts/_crew_common`` from ``REPO_DIR``
    regardless of ``repo_dir`` -- see ``gen_theme.render_theme_section``.
    """
    agents = discover_agents(repo_dir)
    skills = discover_skills(repo_dir)
    commands = gen_commands.discover_commands(repo_dir)

    agents_page, agent_warnings = render_agents(agents)
    # The theme fragment is appended BEFORE the count-guard below runs, so
    # the guard counts the fragment too. That is safe: the fragment carries
    # no "### `name`" heading of its own (see gen_theme's docstring, pinned
    # by test_gen_theme.py::HeadingShapeTest), so it cannot inflate the
    # count -- and if it ever did, check_count would fail the build loudly
    # rather than miscount silently.
    agents_page = agents_page.rstrip() + "\n\n" + gen_theme.render_theme_section()
    skills_page, skill_warnings = render_skills(skills)
    commands_page, commands_warnings = gen_commands.render_commands(commands)
    lifecycle_page, lifecycle_warnings = gen_lifecycle.render_lifecycle(repo_dir)

    check_count("agents", agents_page, agent_paths(repo_dir), repo_dir)
    check_count("skills", skills_page, skill_paths(repo_dir), repo_dir)
    check_count(
        "commands", commands_page, gen_commands.command_paths(repo_dir), repo_dir
    )

    warnings = (
        agents.warnings
        + agent_warnings
        + skills.warnings
        + skill_warnings
        + commands.warnings
        + commands_warnings
        + lifecycle_warnings
    )
    return {
        "agents.md": agents_page,
        "skills.md": skills_page,
        "commands.md": commands_page,
        "lifecycle.md": lifecycle_page,
    }, warnings


def generate(
    repo_dir: Path | None = None,
    out_dir: Path | None = None,
    *,
    check_only: bool = False,
) -> dict[str, int]:
    """Write all four pages; return the rendered agents/skills counts.

    Safe to call from a MkDocs ``on_pre_build`` hook. Raises
    :class:`CatalogError` on any problem, which fails the build.

    The returned dict stays ``{"agents": n, "skills": m}``, the same shape it
    has always had -- ``test_gen_catalog.py::TestRendering.test_writes_both_pages``
    asserts it by exact equality, so a third ``"commands"`` key would fail that
    assertion for a reason that has nothing to do with what it is actually
    guarding. The CLI below still reports a commands count in its closing
    message -- it just gets it from the live directory listing directly, the
    same number ``check_count`` already proved the rendered page matches,
    rather than from this dict.
    """
    repo_dir = Path(repo_dir) if repo_dir else REPO_DIR
    out_dir = Path(out_dir) if out_dir else DEFAULT_OUT_DIR

    pages, warnings = build_pages(repo_dir)
    for warning in warnings:
        print(f"gen_catalog: warning: {warning}", file=sys.stderr)

    if check_only:
        drift = []
        for filename, text in pages.items():
            target = out_dir / filename
            current = target.read_text(encoding="utf-8") if target.is_file() else None
            if current != text:
                drift.append(str(target))
        if drift:
            raise CatalogError(
                "--check: these pages are stale or hand-edited, rerun "
                "gen_catalog.py: " + ", ".join(drift)
            )
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        for filename, text in pages.items():
            (out_dir / filename).write_text(text, encoding="utf-8", newline="\n")

    return {
        "agents": len(ITEM_HEADING_RE.findall(pages["agents.md"])),
        "skills": len(ITEM_HEADING_RE.findall(pages["skills.md"])),
    }


def on_pre_build(config) -> None:  # noqa: ANN001 - MkDocs hook signature
    """MkDocs hook entry point, for `hooks:` in mkdocs.yml. Checks, never writes.

    Registered as `hooks: [gen_catalog.py]` -- this module sits at
    `docs_site/gen_catalog.py`, not under `docs_site/hooks/`, and is pointed at
    directly rather than being re-exported through a one-line shim in `hooks/`.
    A shim there would have to put `docs_site/` on `sys.path` to import this
    module, which is a worse thing to own than a path with a `/` fewer in it.
    Like the other two hooks it resolves its own root from `__file__`
    (`REPO_DIR`) and signals failure by raising, which fails the build.

    WHY `check_only=True` AND NOT `generate()`
    ------------------------------------------
    `agents.md` and `skills.md` are generated artefacts that are also *tracked
    source files* under `docs_dir`. A writing hook rewrites them mid-build:
    measured on this repo, `mkdocs build` silently took the committed page from
    11 item sections to 17 and exited 0. That is unacceptable twice over -- a
    build must not mutate the working tree, and rewriting the page in the same
    process that publishes it launders drift instead of reporting it. The
    guarantee worth having is the opposite one: a build refuses when the
    committed pages do not match a fresh render, and says so.

    Regenerating is a deliberate act: run `python docs_site/gen_catalog.py` and
    commit the result.
    """
    generate(check_only=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo-dir", type=Path, default=REPO_DIR, help="repo root (default: %(default)s)"
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="where the generated pages are written (default: %(default)s)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not write; fail if the pages on disk differ from a fresh render",
    )
    args = parser.parse_args(argv)

    try:
        counts = generate(args.repo_dir, args.out_dir, check_only=args.check)
    except CatalogError as exc:
        print(f"gen_catalog: ERROR: {exc}", file=sys.stderr)
        return 1

    # `commands` is not one of `counts`' keys (see generate()'s docstring for
    # why), so it is read here straight from the live directory listing --
    # the same number check_count already proved the rendered page matches.
    commands_count = len(gen_commands.command_paths(args.repo_dir))
    verb = "verified" if args.check else "wrote"
    print(
        f"gen_catalog: {verb} {counts['agents']} agents, {counts['skills']} skills "
        f"and {commands_count} commands"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
