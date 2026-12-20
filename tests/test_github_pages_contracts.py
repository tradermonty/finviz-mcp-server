"""GitHub Pages usage guides must match the current MCP tool contract.

Tool-name checks are presence-only: they verify that every registered tool is
mentioned, but they cannot detect wrong parameters in examples. Example
parameters were verified against real tool signatures manually.
"""

import re
from pathlib import Path

from src import server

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
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        missing = [tool.name for tool in tools if tool.name not in text]
        assert not missing, f"{path.name} missing tools: {missing}"


def test_usage_guides_have_current_setup_security_and_no_legacy_names():
    for path in GUIDES:
        text = path.read_text(encoding="utf-8")
        for legacy in LEGACY:
            assert legacy not in text, f"{path.name} contains stale string: {legacy}"
        assert "pip install -e ." in text
        assert "finviz-mcp-server setup" in text
        assert "finviz-mcp-server doctor" in text
        assert "MCP_ALLOWED_HOSTS" in text
        assert "MCP_ALLOWED_ORIGINS" in text
        assert "Security and Docker" in text or "セキュリティとDocker" in text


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
