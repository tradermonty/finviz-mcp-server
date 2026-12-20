"""Exercise the public MCP handshake and prompt API without market data calls."""

import re
import sys
from pathlib import Path

import pytest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from src.server import server
from src.server_instructions import server_instructions


async def test_agent_guidance_over_stdio():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(Path(__file__).resolve().parents[1]),
        env={"FINVIZ_API_KEY": "", "EDGAR_USER_AGENT": "", "MCP_TRANSPORT": "stdio"},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        init = await client.initialize()
        assert "Elite API key is missing" in init.instructions
        assert "EDGAR_USER_AGENT is missing" in init.instructions
        assert init.capabilities.prompts is not None
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert set(re.findall(r"`(\w+)`", init.instructions)) <= tools

        prompts = {p.name: p for p in (await client.list_prompts()).prompts}
        free = prompts["free_screener_link"]
        assert [(arg.name, arg.required) for arg in free.arguments] == [
            ("criteria", True)
        ]
        criteria = "配当利回り3%超の小型株"
        request = await client.get_prompt(free.name, {"criteria": criteria})
        assert criteria in request.messages[0].content.text
        assert "Do not report matches" in request.messages[0].content.text

        workflows = {
            "free_screener_link": {"build_finviz_screener_url"},
            "post_earnings_review": {"earnings_trade_analyzer", "get_stock_news"},
            "dividend_pullback_review": {
                "dividend_growth_pullback_screener",
                "get_multiple_stocks_fundamentals",
            },
        }
        for name, expected in workflows.items():
            assert prompts[name].description
            result = request if name == free.name else await client.get_prompt(name)
            [message] = result.messages
            assert message.role == "user"
            references = set(re.findall(r"`(\w+)`", message.content.text))
            assert expected <= references <= tools


def test_configuration_status_omits_key_and_edgar_contact(monkeypatch):
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("EDGAR_USER_AGENT", "Example test@example.com")
    guidance = server_instructions()
    assert "Elite API key is configured, unverified" in guidance
    assert "EDGAR_USER_AGENT is configured" in guidance
    assert "synthetic-key" not in guidance
    assert "test@example.com" not in guidance


@pytest.mark.parametrize("criteria", [" ", "synthetic-key", "auth=demo-secret"])
async def test_free_prompt_rejects_blank_or_sensitive_criteria(monkeypatch, criteria):
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-key")
    with pytest.raises(ValueError, match="Error rendering prompt") as error:
        await server.get_prompt("free_screener_link", {"criteria": criteria})
    assert "synthetic-key" not in str(error.value)
    assert "demo-secret" not in str(error.value)
