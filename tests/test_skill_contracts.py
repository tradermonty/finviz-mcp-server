"""Validate the distributed skill against the running MCP registry, offline."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from src import server

SKILL = Path(__file__).resolve().parents[1] / "skills" / "finviz-mcp"
REFERENCES = SKILL / "references"


def test_skill_metadata_and_bundled_links():
    entry = SKILL / "SKILL.md"
    start, metadata, body = entry.read_text(encoding="utf-8").split("---\n", 2)
    assert not start
    assert f"name: {SKILL.name}" in metadata.splitlines()
    assert re.search(r"^description: \S", metadata, re.MULTILINE)
    references = set(REFERENCES.glob("*.md"))
    assert references
    for path in references:
        assert f"]({path.relative_to(SKILL).as_posix()})" in body
    for path in [entry, *references]:
        for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            assert (path.parent / link).resolve() in references, (path, link)


async def test_tool_selection_matches_registry():
    tools = {tool.name for tool in await server.server.list_tools()}
    guide = (REFERENCES / "tool-selection.md").read_text(encoding="utf-8")
    assert set(re.findall(r"`(\w+)`", guide)) == tools


async def test_public_filter_examples_round_trip():
    guide = (REFERENCES / "filter-codes.md").read_text(encoding="utf-8")
    examples = re.findall(r"```json\n(.*?)\n```", guide, re.DOTALL)
    assert examples
    for example in examples:
        args = json.loads(example)
        result = await server.server.call_tool("build_finviz_screener_url", args)
        content = (
            result.content
            if hasattr(result, "content")
            else (result[0] if isinstance(result, tuple) else result)
        )
        url = urlsplit(content[0].text)
        assert url.hostname == "finviz.com"
        query = parse_qs(url.query)
        assert query["f"] == [args["filters"]]
        if "order" in args:
            assert query["o"] == [args["order"]]


async def test_workflow_examples_use_registered_arguments():
    guide = (REFERENCES / "screening-workflows.md").read_text(encoding="utf-8")
    schemas = {
        tool.name: tool.input_schema for tool in await server.server.list_tools()
    }
    examples = re.findall(r"`(\w+)`[^`]*?```json\n(.*?)\n```", guide, re.DOTALL)
    assert len(examples) == guide.count("```json") > 0
    for name, raw in examples:
        args = json.loads(raw)
        schema = schemas[name]
        assert (
            set(schema.get("required", []))
            <= args.keys()
            <= schema["properties"].keys()
        )
