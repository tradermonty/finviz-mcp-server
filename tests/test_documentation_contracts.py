"""Documentation must stay aligned with the registered MCP tools and local links."""

import re
from pathlib import Path

import pytest

from src import server

ROOT = Path(__file__).resolve().parents[1]
DOCS = [
    ROOT / "README.md",
    ROOT / "README_ja.md",
    ROOT / "docs" / "tools_reference.md",
    ROOT / "docs" / "development_guide.md",
    ROOT / "docs" / "setup.md",
]
LEGACY_STRINGS = (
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
    "IMPLEMENTATION_COMPLETE",
    "MCP_SERVER_PORT",
    "test_live_features",
)


async def test_tools_reference_covers_every_registered_tool():
    tools = await server.server.list_tools()
    reference = (ROOT / "docs" / "tools_reference.md").read_text()
    for tool in tools:
        assert f"## `{tool.name}`" in reference


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_docs_do_not_reference_legacy_contracts(path):
    text = path.read_text()
    for legacy in LEGACY_STRINGS:
        assert legacy not in text, f"{path.name} contains stale reference: {legacy}"


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_local_markdown_links_exist(path):
    text = path.read_text()
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        target_path = target.split("#", 1)[0]
        if not target_path:
            continue
        resolved = (path.parent / target_path).resolve()
        assert resolved.exists(), f"{path.name} has broken link: {target}"
