"""Every MCP tool parameter reaches the client with a description.

Assistants choose arguments from the schema's descriptions, not the docstring, and
MCP directories grade servers on them. Runs offline (no model, no network).
"""
import asyncio

from worth_your_read import server, tooldocs


def test_every_tool_parameter_is_described():
    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) >= 8
    for t in tools:
        bare = [k for k, v in t.inputSchema.get("properties", {}).items() if not v.get("description")]
        assert not bare, f"{t.name}: no description for {bare}"


def test_docstring_args_are_parsed_with_continuation_lines():
    doc = """Do a thing.

    Args:
        claim: the claim to check.
        passes: judge this many times
            and take the majority.
        other: not a parameter here.

    min_confidence (0-1): screen out weaker
    sources, so only strong ones stay.
    """
    got = tooldocs.from_docstring(doc, {"claim", "passes", "min_confidence"})
    assert got == {"claim": "the claim to check.",
                   "passes": "judge this many times and take the majority.",
                   "min_confidence": "screen out weaker sources, so only strong ones stay."}


def test_extra_entries_name_real_parameters():
    import inspect
    for tool, params in tooldocs.EXTRA.items():
        sig = inspect.signature(getattr(server, tool))
        assert set(params) <= set(sig.parameters), tool


def test_mcp_registry_entry_matches_the_package():
    """The release workflow lists server.json in the MCP Registry; its versions must
    match pyproject's, and the README (the PyPI description) must carry the
    mcp-name marker the registry checks for ownership."""
    import json
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    version = re.search(r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(), re.M).group(1)
    entry = json.loads((root / "server.json").read_text())
    assert entry["version"] == entry["packages"][0]["version"] == version
    assert entry["packages"][0]["identifier"] == "worth-your-read"
    assert f"mcp-name: {entry['name']}" in (root / "README.md").read_text()


def test_zotero_plugin_version_follows_the_package():
    """The release workflow builds worth-your-read-<version>.xpi from the manifest and
    refuses a tag that doesn't match it."""
    import json
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    version = re.search(r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(), re.M).group(1)
    assert json.loads((root / "zotero-plugin" / "manifest.json").read_text())["version"] == version
