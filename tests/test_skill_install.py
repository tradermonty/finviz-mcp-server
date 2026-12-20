"""Offline checks for the skill installer and opt-in Claude Code setup."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from src import cli, skill_installer

BUNDLE = Path(__file__).resolve().parents[1] / "skills" / "finviz-mcp"
CLAUDE_SKILL = Path(".claude/skills/finviz-mcp")
SETUP = ["setup", "--client", "claude-code", "--with-skill"]


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_dotenv", lambda: False)
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=AssertionError))
    monkeypatch.setattr(cli, "validate_finviz_key", Mock(side_effect=AssertionError))
    monkeypatch.setattr("requests.Session.request", Mock(side_effect=AssertionError))


def _files(directory):
    return {
        path.relative_to(directory): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize(
    "client,root", [("claude-code", ".claude"), ("codex", ".agents")]
)
def test_install_skill_is_offline_and_repeatable(tmp_path, monkeypatch, client, root):
    monkeypatch.setattr(cli, "load_dotenv", Mock(side_effect=AssertionError))
    args = ["install-skill", "--client", client]
    assert cli.main([*args, "--dry-run"]) == 0
    assert not list(tmp_path.iterdir())

    target = Path(root) / "skills" / "finviz-mcp"
    expected = {target / path: data for path, data in _files(BUNDLE).items()}
    assert target / "SKILL.md" in expected
    assert len(expected) == 6
    for _ in range(2):
        assert cli.main(args) == 0
        assert _files(tmp_path) == expected


@pytest.mark.parametrize("change", ["SKILL.md", "references/notes.md"])
def test_user_files_block_install_and_config_write(tmp_path, change):
    install = ["install-skill", "--client", "claude-code"]
    assert cli.main(install) == 0
    path = tmp_path / CLAUDE_SKILL / change
    # Editing one byte must be detected even when the file size stays the same.
    path.write_bytes(b"!" + path.read_bytes()[1:] if path.exists() else b"notes")
    (tmp_path / ".claude.json").write_text("{}", encoding="utf-8")
    before = _files(tmp_path)
    for command in (install, [*SETUP, "--free"]):
        assert cli.main(command) == 1
        assert _files(tmp_path) == before


def test_symlink_destination_is_not_followed(tmp_path):
    target = tmp_path / CLAUDE_SKILL
    target.parent.mkdir(parents=True)
    other = tmp_path / "elsewhere"
    other.mkdir()
    try:
        target.symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("Platform does not allow symlinks")
    assert cli.main(["install-skill", "--client", "claude-code"]) == 1
    assert target.is_symlink() and not list(other.iterdir())


@pytest.mark.parametrize("mode", ["--free", "--skip-validation"])
def test_combined_setup_keeps_credentials_out_of_skill(
    tmp_path, monkeypatch, capsys, mode
):
    key = "synthetic-elite-secret"
    monkeypatch.setenv("FINVIZ_API_KEY", key)
    assert cli.main([*SETUP, mode, "--dry-run"]) == 0
    assert not list(tmp_path.iterdir())
    assert cli.main([*SETUP, mode]) == 0
    config = json.loads((tmp_path / ".claude.json").read_text(encoding="utf-8"))
    env = config["mcpServers"]["finviz"]["env"]
    assert env.get("FINVIZ_API_KEY") == (None if mode == "--free" else key)
    assert _files(tmp_path / CLAUDE_SKILL) == _files(BUNDLE)
    output = capsys.readouterr()
    assert key not in output.out + output.err


@pytest.mark.parametrize(
    "client", ["auto", "all", "cursor", "claude-code,cursor", "codex"]
)
def test_combined_setup_requires_explicit_claude_code(tmp_path, client):
    assert cli.main(["setup", "--client", client, "--with-skill"]) == 1
    assert not list(tmp_path.iterdir())


def test_bad_config_prevents_skill_install(tmp_path):
    config = tmp_path / ".claude.json"
    config.write_text("{invalid", encoding="utf-8")
    assert cli.main([*SETUP, "--free"]) == 1
    assert list(tmp_path.iterdir()) == [config]
    assert config.read_text(encoding="utf-8") == "{invalid"


@pytest.mark.parametrize(
    "path", [CLAUDE_SKILL.parent, CLAUDE_SKILL, CLAUDE_SKILL / "settings.json"]
)
def test_config_and_skill_paths_must_be_disjoint(tmp_path, path):
    args = [*SETUP, "--free", "--config-path", str(tmp_path / path)]
    assert cli.main(args) == 1
    assert not list(tmp_path.iterdir())


def test_missing_bundle_prevents_partial_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(skill_installer, "BUNDLE", tmp_path / "missing")
    assert cli.main([*SETUP, "--free"]) == 1
    assert not list(tmp_path.iterdir())


def test_plain_setup_does_not_install_a_skill(tmp_path):
    assert cli.main(["setup", "--client", "claude-code", "--free"]) == 0
    assert list(tmp_path.iterdir()) == [tmp_path / ".claude.json"]
