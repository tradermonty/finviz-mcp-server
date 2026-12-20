"""Public browser links and keyless setup need neither HTTP nor credentials."""

import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import cli, server


@pytest.mark.parametrize("key", [None, "synthetic-secret"])
async def test_public_url_uses_no_client_or_key(monkeypatch, key):
    if key:
        monkeypatch.setenv("FINVIZ_API_KEY", key)
    else:
        monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr("requests.Session.request", Mock(side_effect=AssertionError))
    result = await server.server.call_tool(
        "build_finviz_screener_url", {"filters": "cap_small, fa_div_o3"}
    )
    content = (
        result.content
        if hasattr(result, "content")
        else (result[0] if isinstance(result, tuple) else result)
    )
    assert (
        content[0].text
        == "https://finviz.com/screener/stocks?v=111&f=cap_small,fa_div_o3"
    )


def test_public_grouping_and_sort():
    filters = "theme_artificialintelligence|cybersecurity,sh_relvol_o1.5"
    link = server.build_finviz_screener_url(filters, "valuation", "-marketcap")[0]
    assert parse_qs(urlsplit(link.text).query) == {
        "v": ["121"],
        "f": [filters],
        "o": ["-marketcap"],
    }


@pytest.mark.parametrize(
    "filters,extra",
    [
        ("", {}),
        ("cap_small&auth=private", {}),
        ("cap_small%26x", {}),
        ("https://other.example", {}),
        ("auth_secret", {}),
        ("cap_", {}),
        ("cap_small", {"order": "-marketcap&v=111"}),
        ("cap_small", {"view": "elite"}),
        (",".join(["cap_small"] * 31), {}),
    ],
)
async def test_bad_url_inputs(filters, extra):
    with pytest.raises(ToolError):
        await server.server.call_tool(
            "build_finviz_screener_url", {"filters": filters, **extra}
        )


def test_free_setup_and_upgrade(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    target = ["--client", "cursor", "--config-path", str(path)]
    monkeypatch.setenv("FINVIZ_API_KEY", "ambient-secret")
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=AssertionError))
    monkeypatch.setattr(cli, "validate_finviz_key", Mock(side_effect=AssertionError))
    assert cli.main(["doctor", "--free", *target]) == 1
    assert cli.main(["setup", "--free", "--dry-run", *target]) == 0
    assert not path.exists()
    assert cli.main(["setup", "--free", *target]) == 0
    assert "FINVIZ_API_KEY" not in path.read_text()
    assert cli.main(["doctor", "--free", *target]) == 0
    assert cli.main(["setup", "--skip-validation", *target]) == 0
    assert cli.main(["setup", "--free", *target]) == 0
    entry = json.loads(path.read_text())["mcpServers"]["finviz"]
    assert entry["env"]["FINVIZ_API_KEY"] == "ambient-secret"
    assert "ambient-secret" not in capsys.readouterr().out
