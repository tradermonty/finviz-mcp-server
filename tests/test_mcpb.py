"""Offline packaging, host configuration and privacy checks for Claude Desktop."""

import json
import os
import runpy
import shutil
import subprocess
import sys
import tomllib
import zipfile
from unittest.mock import Mock, patch

import pytest

from scripts.build_mcpb import ROOT, build_bundle


def test_bundle_tracks_runtime_metadata_and_sources(tmp_path):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    bundle = build_bundle(ROOT, tmp_path)
    assert bundle.name == f"{project['name']}-{project['version']}.mcpb"
    assert bundle.read_bytes() == build_bundle(ROOT, tmp_path / "again").read_bytes()
    with zipfile.ZipFile(bundle) as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read("manifest.json"))
        runtime = tomllib.loads(archive.read("pyproject.toml").decode())
        assert runtime == {
            "project": {
                key: project[key]
                for key in ("name", "version", "requires-python", "dependencies")
            }
        }
        assert manifest["name"] == project["name"]
        assert manifest["version"] == project["version"]
        assert manifest["manifest_version"] == "0.4"
        assert (
            manifest["compatibility"]["runtimes"]["python"]
            == project["requires-python"]
        )
        assert set(manifest["compatibility"]["platforms"]) == {"darwin", "win32"}
        assert manifest["tools_generated"]
        server = manifest["server"]
        assert server["type"] == "uv"
        assert server["entry_point"] == "main.py"
        config = server["mcp_config"]
        assert config["command"] == "uv"
        assert config["args"] == ["run", "--directory", "${__dirname}", "main.py"]
        assert set(manifest["user_config"]) == {"finviz_api_key", "edgar_user_agent"}
        for key, setting in manifest["user_config"].items():
            assert setting["sensitive"] and not setting["required"]
            assert setting["default"] == ""
            assert config["env"]["MCPB_" + key.upper()] == "${user_config." + key + "}"
        for name in (
            "LICENSE",
            "main.py",
            "src/server.py",
            "src/finviz_client/base.py",
        ):
            assert name in archive.namelist()
        assert (
            archive.read("main.py").decode() == (ROOT / "desktop/main.py").read_text()
        )


def test_only_tracked_python_sources_and_explicit_assets(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "desktop", tmp_path / "desktop")
    for name in ("pyproject.toml", "LICENSE"):
        shutil.copy(ROOT / name, tmp_path)
    src = tmp_path / "src"
    src.mkdir()
    for name in ("server.py", "__init__.py"):
        (src / name).touch()
    (src / "notes.txt").write_text("synthetic-private-value")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "src"], cwd=tmp_path, check=True)
    for name in ("src/local.py", "src/.env", ".env", "desktop/.env"):
        (tmp_path / name).write_text("synthetic-private-value")
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-private-value")
    monkeypatch.setenv("EDGAR_USER_AGENT", "synthetic-private-value")
    with zipfile.ZipFile(build_bundle(tmp_path, tmp_path / "out")) as archive:
        assert set(archive.namelist()) == {
            "manifest.json",
            "pyproject.toml",
            "main.py",
            "LICENSE",
            "src/server.py",
            "src/__init__.py",
        }
        for name in archive.namelist():
            assert b"synthetic-private-value" not in archive.read(name)
    (src / "server.py").unlink()
    (src / "server.py").symlink_to(tmp_path / ".env")
    with pytest.raises(ValueError, match="symlink"):
        build_bundle(tmp_path, tmp_path / "out")


@pytest.mark.parametrize(
    "settings,expected",
    [
        ({}, ("", "")),
        ({"MCPB_FINVIZ_API_KEY": " ", "MCPB_EDGAR_USER_AGENT": ""}, ("", "")),
        (
            {
                "MCPB_FINVIZ_API_KEY": "${user_config.finviz_api_key}",
                "MCPB_EDGAR_USER_AGENT": "${user_config.edgar_user_agent}",
            },
            ("", ""),
        ),
        (
            {
                "MCPB_FINVIZ_API_KEY": " synthetic-key ",
                "MCPB_EDGAR_USER_AGENT": " Test User user@example.com ",
            },
            ("synthetic-key", "Test User user@example.com"),
        ),
        (
            {
                "MCPB_FINVIZ_API_KEY": "synthetic-key",
                "MCPB_EDGAR_USER_AGENT": "Test User\r\nuser@example.com",
            },
            ("synthetic-key", ""),
        ),
    ],
)
def test_launcher_uses_only_extension_settings(settings, expected, capsys):
    shell = {
        "FINVIZ_API_KEY": "inherited-key",
        "EDGAR_USER_AGENT": "inherited-contact",
        "MCP_TRANSPORT": "sse",
        **settings,
    }
    server = Mock()
    with (
        patch.dict(os.environ, shell, clear=True),
        patch.dict(sys.modules, {"src.server": server}),
    ):
        runpy.run_path(str(ROOT / "desktop/main.py"), run_name="__main__")
        server.cli_main.assert_called_once_with()
        assert os.environ["MCP_TRANSPORT"] == "stdio"
        assert os.environ["PYTHON_DOTENV_DISABLED"] == "1"
        assert (
            os.environ["FINVIZ_API_KEY"],
            os.environ["EDGAR_USER_AGENT"],
        ) == expected
        assert not settings.keys() & os.environ.keys()
    out, err = capsys.readouterr()
    assert out == ""
    assert not any(
        value in err for value in ("synthetic", "inherited", "user@example.com")
    )
