"""Smoke-test a trusted MCPB using the manifest command outside the checkout."""

import asyncio
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root: Path) -> None:
    manifest = json.loads((root / "manifest.json").read_bytes())
    config = manifest["server"]["mcp_config"]
    # Interpolate defaults like the host, without reading the user's settings.
    defaults = {
        "${user_config." + key + "}": field["default"]
        for key, field in manifest["user_config"].items()
    }
    params = StdioServerParameters(
        command=config["command"],
        args=[arg.replace("${__dirname}", str(root)) for arg in config["args"]],
        env={key: defaults.get(val, val) for key, val in config["env"].items()},
        cwd=root.parent,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            hello = await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            print(f"Initialized {hello.server_info.name} with {len(names)} tools")
            if not {"build_finviz_screener_url", "list_available_fields"} <= names:
                raise RuntimeError("Missing free tools")
            fields = await session.call_tool("list_available_fields", arguments={})
            if fields.is_error or not fields.content:
                raise RuntimeError("Field discovery failed")
            filters = "cap_small,fa_div_o3"
            result = await session.call_tool(
                "build_finviz_screener_url", arguments={"filters": filters}
            )
            if (
                result.is_error
                or not result.content
                or result.content[0].type != "text"
            ):
                raise RuntimeError("Public link generation failed")
            url = urlsplit(result.content[0].text)
            if (
                url.scheme != "https"
                or url.netloc != "finviz.com"
                or url.path != "/screener/stocks"
                or parse_qs(url.query).get("f") != [filters]
            ):
                raise RuntimeError("Unexpected public screener link")
            print("Keyless field discovery and public screener link passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp) / "Finviz MCP Server"
        with zipfile.ZipFile(sys.argv[1]) as bundle:
            bundle.extractall(directory)
        asyncio.run(asyncio.wait_for(check(directory), timeout=180))
