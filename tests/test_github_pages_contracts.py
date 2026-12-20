"""GitHub Pages usage guides must match the current MCP tool contract.

Check that the guides mention every tool. For the relative strength example,
also compare the documented arguments with the registered MCP schema.
"""

import json
import re
from pathlib import Path

from src import server
from src.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
ARTICLES = ROOT / "articles"
GUIDES = [
    ARTICLES / "html" / "finviz-mcp-server-usage-guide-en.html",
    ARTICLES / "html" / "finviz-mcp-server-usage-guide-ja.html",
]
LEGACY = (
    "finviz_get_",
    "finviz_earnings_",
    "finviz_volume_",
    "finviz_uptrend_",
    "finviz_dividend_",
    "finviz_etf_",
    "finviz_upcoming_",
    "finviz_sector_",
    "finviz_industry_",
    "finviz_country_",
    "finviz_capitalization_",
    "finviz_technical_",
    "export.ashx",
    "MCP_SERVER_PORT",
)


async def test_usage_guides_cover_every_registered_tool():
    tools = await server.server.list_tools()
    readme = (ARTICLES / "README.md").read_text(encoding="utf-8")
    assert f"{len(tools)}-tool" in readme and f"{len(tools)}ツール" in readme
    index = (ARTICLES / "index.html").read_text(encoding="utf-8")
    assert f"{len(tools)} MCP tools" in index and f"{len(tools)}ツール" in index
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        missing = [tool.name for tool in tools if tool.name not in text]
        assert not missing, f"{path.name} missing tools: {missing}"


async def test_relative_strength_example_matches_tool_and_stays_out_of_reit_filters():
    name = "relative_strength_screener"
    tools = await server.server.list_tools()
    schema = next(tool.input_schema for tool in tools if tool.name == name)
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        dividend = text.split('id="dividend"', 1)[1].split('id="advanced"', 1)[0]
        assert "custom_screener(" in dividend and name not in dividend, path.name
        example = re.search(rf"{name}\((.*?)\)", text, re.DOTALL)
        assert example, path.name
        arguments = set(re.findall(r"(\w+)\s*=", example.group(1)))
        assert arguments == set(schema["properties"]), path.name
        assert f"<td><code>{name}</code></td>" in text, path.name


def test_usage_guides_have_current_setup_security_and_no_legacy_names():
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        for legacy in LEGACY:
            assert legacy not in text, f"{path.name} contains stale string: {legacy}"
        assert "MCP_ALLOWED_HOSTS" in text
        assert "MCP_ALLOWED_ORIGINS" in text
        assert "Security and Docker" in text or "セキュリティとDocker" in text


def test_setup_guides_use_the_installed_cli_and_project_venv():
    parser = build_parser()
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        setup = text.split('id="setup"', 1)[1].split('id="morning"', 1)[0]
        blocks = re.findall(r"<pre><code>(.*?)</code></pre>", setup, re.DOTALL)
        install = next(block for block in blocks if "git clone" in block)
        assert install.index("cd finviz-mcp-server") < install.index("-m venv venv")
        assert install.index("-m venv venv") < install.index("pip install -e .")
        config = json.loads(next(block for block in blocks if '"mcpServers"' in block))
        entry = config["mcpServers"]["finviz"]
        assert (
            Path(entry["command"]) == Path(entry["cwd"]) / "venv/bin/finviz-mcp-server"
        )
        for subcommand in ("setup", "doctor"):
            command = f"finviz-mcp-server {subcommand} --client claude-desktop"
            assert any(command in block.splitlines() for block in blocks), path.name
            assert parser.parse_args(command.split()[1:]).command == subcommand
            free = f"finviz-mcp-server {subcommand} --free --client claude-desktop"
            assert any(free in block.splitlines() for block in blocks), path.name
            assert parser.parse_args(free.split()[1:]).free
        assert "build_finviz_screener_url" in setup
        assert blocks[0] == "pipx install finviz-mcp-server"
        assert "https://pypi.org/project/finviz-mcp-server/" in setup
        assert 'id="free"' in setup and 'id="elite"' in setup


def test_market_overview_smoke_test_and_catalog_describe_etf_quotes():
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        smoke = text.split("<h3>Step 4", 1)[1].split('id="morning"', 1)[0]
        purpose = text.split("<code>get_market_overview</code></td><td>", 1)[1]
        purpose = purpose.split("</td>", 1)[0]
        assert all(ticker in smoke for ticker in ("SPY", "QQQ")), path.name
        assert "ETF" in purpose and "VIX" not in smoke + purpose, path.name


def test_docker_guidance_distinguishes_container_bind_from_host_port():
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        security = text.split('id="security"', 1)[1].split('id="troubleshooting"', 1)[0]
        assert "MCP_HOST=127.0.0.1" in security, path.name
        assert "-e MCP_HOST=0.0.0.0" in security, path.name
        assert "-p 127.0.0.1:8000:8000" in security, path.name


def test_pages_index_links_both_guides_and_relative_links_exist():
    index = (ARTICLES / "index.html").read_text(encoding="utf-8")
    assert "html/finviz-mcp-server-usage-guide-en.html" in index
    assert "html/finviz-mcp-server-usage-guide-ja.html" in index
    for page in [ARTICLES / "index.html", *GUIDES]:
        text = page.read_text(encoding="utf-8")
        for target in re.findall(r'href="([^"]+)"', text):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            assert (
                (page.parent / target_path).resolve().exists()
            ), f"{page.name} has broken link: {target}"
