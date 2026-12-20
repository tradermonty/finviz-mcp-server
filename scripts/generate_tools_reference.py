#!/usr/bin/env python3
"""Generate docs/tools_reference.md from the registered FastMCP tools."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import server as server_module  # noqa: E402


def _escape_cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _format_type(prop):
    if "anyOf" in prop:
        types = []
        for option in prop["anyOf"]:
            item_type = option.get("type")
            if item_type == "null":
                continue
            if item_type == "array":
                types.append(f"list[{option.get('items', {}).get('type', 'any')}]")
            else:
                types.append(item_type or "any")
        return " | ".join(sorted(types)) or "any"
    item_type = prop.get("type", "any")
    if item_type == "array":
        return f"list[{prop.get('items', {}).get('type', 'any')}]"
    return item_type


def _summary(description):
    lines = []
    for line in (description or "").strip().splitlines():
        if line.strip().startswith("Args:"):
            break
        lines.append(line.rstrip())
    return "\n".join(lines).strip() or "No description."


async def main():
    tools = await server_module.server.list_tools()
    lines = [
        "# Finviz MCP Server - Tools Reference",
        "",
        "Generated from the registered MCPServer tools by "
        "`scripts/generate_tools_reference.py`.",
        "",
        f"Total tools: {len(tools)}",
        "",
    ]
    for tool in tools:
        lines.extend([f"## `{tool.name}`", "", _summary(tool.description), ""])
        schema = tool.input_schema or {}
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        if props:
            lines.extend(
                [
                    "| Parameter | Type | Required | Default |",
                    "|---|---|---|---|",
                ]
            )
            for name, prop in props.items():
                default = prop.get("default", "")
                if default is None:
                    default = "null"
                elif isinstance(default, bool):
                    default = str(default).lower()
                elif default == "":
                    default = "-"
                else:
                    default = str(default)
                lines.append(
                    f"| `{_escape_cell(name)}` | `{_escape_cell(_format_type(prop))}` | "
                    f"{'yes' if name in required else 'no'} | `{_escape_cell(default)}` |"
                )
            lines.append("")
        else:
            lines.extend(["No parameters.", ""])
    (ROOT / "docs" / "tools_reference.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
