"""Render the Agents and Skills pages for docs.nescio-ai.org.

Owns the agent/skill page bodies: bucketing items through the routing tables
(:func:`_group`), the "At a glance" table, the per-item meta lines
(``_agent_meta``, ``_skill_meta``, ``_split_tool_list``) and the two page
renderers, :func:`render_agents` and :func:`render_skills`. The tables
themselves live in ``catalog_groups.py``; discovery and the entry points
(``build_pages``, ``generate``, the MkDocs hook) stay in ``gen_catalog.py``,
which re-exports everything here so ``gen_catalog.render_agents`` and friends
keep working.

Why this is not in ``gen_catalog.py``: that file was 679 lines against the
module tripwire (400 lines at the time). Moving only the tables left it at ~533, so the
rendering moved too.

Stdlib only, like its siblings. Both imports below are top-level on purpose --
see the comment above the ``catalog_core`` import in ``gen_catalog.py``
(mkdocs 1.6.1 ``Hooks._load_hook`` only has ``docs_site/`` on ``sys.path``
while the hook module executes).
"""

from __future__ import annotations

from catalog_core import (
    Catalog,
    GENERATED_BANNER,
    Item,
    _source_link,
    generated_banner,
)
from catalog_groups import AGENT_GROUPS, SKILL_GROUPS, UNGROUPED_TITLE


def _group(
    items: list[Item],
    groups: list[tuple[str, list[str]]],
) -> tuple[list[tuple[str, list[Item]]], list[str]]:
    """Bucket items by the curated tables. Never raises over grouping.

    A name in the table with no definition on disk warns; a definition no table
    routes warns and renders under ``UNGROUPED_TITLE``. Both tables get the same
    treatment -- there is no strict mode, deliberately. See the leniency note
    above ``AGENT_GROUPS`` in ``catalog_groups.py``: a rendered page carrying
    an unrouted entry under 'Other' is the outcome worth having, because the
    alternative on offer was refusing to render the page at all.
    """
    by_name = {item.name: item for item in items}
    placed: set[str] = set()
    grouped: list[tuple[str, list[Item]]] = []
    warnings: list[str] = []

    for title, names in groups:
        bucket: list[Item] = []
        for name in names:
            item = by_name.get(name)
            if item is None:
                warnings.append(
                    f"grouping table lists '{name}' under '{title}', but no such "
                    f"definition exists -- drop it from catalog_groups.py"
                )
                continue
            if name in placed:
                warnings.append(f"'{name}' is listed in more than one group")
                continue
            placed.add(name)
            bucket.append(item)
        if bucket:
            grouped.append((title, bucket))

    leftover = [item for item in items if item.name not in placed]

    if leftover:
        warnings.append(
            "not in any grouping table, rendered under "
            f"'{UNGROUPED_TITLE}': " + ", ".join(sorted(i.name for i in leftover))
        )
        grouped.append((UNGROUPED_TITLE, sorted(leftover, key=lambda i: i.name)))
    return grouped, warnings


def _at_a_glance(grouped: list[tuple[str, list[Item]]], column: str) -> list[str]:
    lines = [f"| Group | {column} |", "|---|---|"]
    for title, bucket in grouped:
        names = ", ".join(f"`{item.name}`" for item in bucket)
        lines.append(f"| {title} | {names} |")
    return lines


def _split_tool_list(value: str) -> list[str]:
    """Split a `tools:`/`disallowedTools:` frontmatter value on top-level commas.

    A plain `value.split(",")` breaks a parenthesised entry like
    `Agent(explore, librarian)` into two fragments, because the comma inside
    the parentheses is not a separator between tools — it is part of one
    tool's own argument list. This tracks parenthesis depth and only treats a
    comma as a separator at depth zero, so `Agent(explore, librarian)` stays
    one token while `Read, Write` still splits into two. Each token is
    stripped, and empty tokens (a trailing comma, stray whitespace) are
    dropped.
    """
    tokens: list[str] = []
    current: list[str] = []
    depth = 0
    for char in value:
        if char == "(":
            depth += 1
            current.append(char)
        elif char == ")":
            depth = max(0, depth - 1)
            current.append(char)
        elif char == "," and depth == 0:
            tokens.append("".join(current))
            current = []
        else:
            current.append(char)
    tokens.append("".join(current))
    return [t.strip() for t in tokens if t.strip()]


def _agent_meta(item: Item) -> str:
    parts: list[str] = []
    model = item.meta.get("model")
    if model:
        parts.append(f"**Model** `{model}`")
    denied = item.meta.get("disallowedTools")
    if denied:
        tools = ", ".join(f"`{t}`" for t in _split_tool_list(denied))
        parts.append(f"**Denied tools** {tools}")
    allowed = item.meta.get("tools")
    if allowed:
        tools = ", ".join(f"`{t}`" for t in _split_tool_list(allowed))
        parts.append(f"**Allowed tools** {tools}")
    parts.append(_source_link(item.rel_path))
    return " · ".join(parts)


def _skill_meta(item: Item) -> str:
    parts: list[str] = []
    invocable = item.meta.get("user-invocable", "").lower()
    if invocable and invocable not in {"true", "yes"}:
        parts.append("**Not user-invocable**")
    parts.append(_source_link(item.rel_path))
    return " · ".join(parts)


def render_agents(catalog: Catalog) -> tuple[str, list[str]]:
    grouped, warnings = _group(catalog.items, AGENT_GROUPS)
    count = len(catalog.items)
    lines = [
        generated_banner(
            "the YAML frontmatter of agents/*.md and skills/*/SKILL.md, plus "
            "the theme table in scripts/_crew_common.py"
        ),
        "",
        "# Agents",
        "",
        f"Nescio ships {count} agent definitions in `agents/`. Each one is a Markdown",
        "file whose YAML frontmatter declares a `name`, a `description`, the `model`",
        "it runs on, and its tool restrictions. The `description` is what Claude Code",
        "reads when it decides which agent to dispatch, so it is reproduced verbatim",
        "below.",
        "",
        "Agent names are identifiers, and are set in mono throughout.",
        "",
        "## At a glance",
        "",
    ]
    lines += _at_a_glance(grouped, "Agents")
    lines.append("")

    for title, bucket in grouped:
        lines += [f"## {title}", ""]
        for item in bucket:
            lines += [
                f"### `{item.name}`",
                "",
                item.description,
                "",
                _agent_meta(item),
                "",
            ]

    return "\n".join(lines).rstrip() + "\n", warnings


def render_skills(catalog: Catalog) -> tuple[str, list[str]]:
    grouped, warnings = _group(catalog.items, SKILL_GROUPS)
    count = len(catalog.items)
    lines = [
        GENERATED_BANNER,
        "",
        "# Skills",
        "",
        f"Nescio ships {count} skills in `skills/`. Each one is a directory holding a",
        "`SKILL.md` whose YAML frontmatter declares a `name`, a `description`, and",
        "whether the skill is `user-invocable`. Skills are loaded on demand, and the",
        "`description` is what that decision is made against, so it is reproduced",
        "verbatim below.",
        "",
        "Skill names are identifiers, and are set in mono throughout.",
        "",
        "## At a glance",
        "",
    ]
    lines += _at_a_glance(grouped, "Skills")
    lines.append("")

    for title, bucket in grouped:
        lines += [f"## {title}", ""]
        for item in bucket:
            lines += [
                f"### `{item.name}`",
                "",
                item.description,
                "",
                _skill_meta(item),
                "",
            ]

    return "\n".join(lines).rstrip() + "\n", warnings
