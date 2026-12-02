"""Parameter descriptions and version for the MCP server's tool listing.

FastMCP builds each tool's input schema from the function signature, so the
per-parameter explanations in the docstrings' ``Args:`` sections never reach the
client. Assistants (and directories that grade servers) read a parameter's
description from the schema, so ``describe()`` copies them across after the
tools are registered: each ``name: text`` entry in a tool's docstring becomes
that parameter's description, and the few parameters the docstrings don't
explain get one from ``EXTRA``. It also sets the version the server reports,
which otherwise defaults to the MCP SDK's own.
"""
from __future__ import annotations

import inspect
import re

# Parameters whose docstrings don't explain them in "name: text" form.
EXTRA = {
    "score_answer": {
        "claims": "The answer's claims to check: a list of {claim, reference} objects, "
                  "where reference is a DOI, PMID, PMCID or URL (expected_title is optional).",
    },
    "plan_search": {
        "question": "The research question to plan a search for.",
        "answers": "Answers to the clarifying questions from the first call, keyed by each "
                   "clarifier's id. Leave empty on the first call.",
    },
}

_ENTRY = re.compile(r"^(\s*)(\w+)(?:\s*\([^)]*\))?:\s+(.*)$")


def _is_entry(line: str, params: set[str], indent: int) -> bool:
    """Does this line start a new entry: a known parameter at any indent, or any
    ``word: text`` line at the same indent as the current entry (a sibling)?"""
    m = _ENTRY.match(line)
    return bool(m) and (m.group(2) in params or len(m.group(1)) == indent)


def from_docstring(doc: str, params: set[str]) -> dict[str, str]:
    """{param: text} for each ``name: text`` (or ``name (0-1): text``) line in a
    docstring whose name is one of ``params``, with its indented continuation
    lines joined on."""
    out: dict[str, str] = {}
    lines = inspect.cleandoc(doc or "").splitlines()
    i = 0
    while i < len(lines):
        m = _ENTRY.match(lines[i])
        if m and m.group(2) in params and m.group(2) not in out:
            indent, text = len(m.group(1)), [m.group(3).strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and \
                    len(lines[i]) - len(lines[i].lstrip()) >= indent and not _is_entry(lines[i], params, indent):
                text.append(lines[i].strip())
                i += 1
            out[m.group(2)] = " ".join(text)
            continue
        i += 1
    return out


def describe(app, version: str = "") -> None:
    """Fill in missing parameter descriptions on every registered tool and set the
    version the server reports."""
    for tool in app._tool_manager.list_tools():
        props = (tool.parameters or {}).get("properties", {})
        found = {**from_docstring(tool.fn.__doc__ or "", set(props)), **EXTRA.get(tool.name, {})}
        for name, schema in props.items():
            if not schema.get("description") and found.get(name):
                schema["description"] = found[name]
    if version:
        app._mcp_server.version = version


def package_version() -> str:
    try:
        from importlib.metadata import version
        return version("worth-your-read")
    except Exception:
        return ""
