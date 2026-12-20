"""Offline tests for the Phase 1 setup/doctor/uninstall CLI."""

import json
import os
import stat
from unittest.mock import Mock

import pytest

from src import cli
from src.finviz_client.base import FinvizAuthenticationError


@pytest.fixture(autouse=True)
def _disable_dotenv(monkeypatch):
    monkeypatch.setattr(cli, "load_dotenv", lambda: False)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_build_server_entry_preserves_existing_env(monkeypatch):
    monkeypatch.setattr(cli, "resolve_server_command", lambda: ("/bin/server", []))
    entry = cli.build_server_entry(
        "new-key", {"env": {"OTHER": "value", "FINVIZ_API_KEY": "old"}}
    )
    assert entry == {
        "command": "/bin/server",
        "args": [],
        "env": {
            "OTHER": "value",
            "FINVIZ_API_KEY": "new-key",
            "MCP_TRANSPORT": "stdio",
        },
    }


@pytest.mark.parametrize("transport", ["sse", "streamable-http"])
def test_setup_pins_local_server_to_stdio(tmp_path, monkeypatch, transport):
    from src import server

    path = tmp_path / "config.json"
    existing = {"env": {"MCP_TRANSPORT": transport, "OTHER": "keep"}}
    path.write_text(json.dumps({"mcpServers": {"finviz": existing}}), encoding="utf-8")
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-key")
    args = ["--client", "cursor", "--config-path", str(path)]
    assert cli.main(["setup", *args, "--skip-validation"]) == 0
    env = _read(path)["mcpServers"]["finviz"]["env"]
    assert env["OTHER"] == "keep"
    monkeypatch.setenv("MCP_TRANSPORT", env["MCP_TRANSPORT"])
    run = Mock()
    monkeypatch.setattr(server.server, "run", run)
    assert cli.main([]) == 0
    run.assert_called_once_with(transport="stdio")


@pytest.mark.parametrize("flag", ["--skip-validation", "--dry-run"])
def test_setup_rejects_remote_entry_without_overwriting(tmp_path, monkeypatch, flag):
    path = tmp_path / "config.json"
    remote = {"type": "http", "url": "https://example.invalid/mcp"}
    original = json.dumps({"mcpServers": {"finviz": remote}})
    path.write_text(original, encoding="utf-8")
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-key")
    args = ["setup", "--client", "cursor", "--config-path", str(path), flag]
    assert cli.main(args) == 1
    assert path.read_text(encoding="utf-8") == original
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "args",
    [
        ["--api-key", "synthetic-secret", "setup"],
        ["doctor", "--api-key", "synthetic-secret"],
        ["uninstall", "--api-key=synthetic-secret"],
        ["setup", "--api_key", "synthetic-secret"],
    ],
)
def test_parse_errors_never_echo_api_key(args, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert "usage:" in output.err
    assert "synthetic-secret" not in output.out + output.err


@pytest.fixture
def configured_clients(tmp_path, monkeypatch):
    paths = {name: tmp_path / name for name in cli.CLIENT_NAMES}
    entry = {"env": {"FINVIZ_API_KEY": "synthetic-key"}}
    for path in paths.values():
        path.write_text(json.dumps({"mcpServers": {"finviz": entry}}), encoding="utf-8")
    monkeypatch.setattr(cli, "default_client_paths", lambda: paths)
    return paths


@pytest.mark.parametrize("command", [["setup", "--skip-validation"], ["uninstall"]])
@pytest.mark.parametrize(
    "args",
    [
        ["--client", ""],
        ["--client", "cursor, "],
        ["--client", "cursor", "--config-path", ""],
    ],
)
def test_empty_target_never_changes_configs(
    configured_clients, tmp_path, monkeypatch, command, args
):
    monkeypatch.setenv("FINVIZ_API_KEY", "new-key")
    before = {p: p.read_bytes() for p in configured_clients.values()}
    assert cli.main([*command, *args]) == 1
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize("env_key", [False, True])
@pytest.mark.parametrize(
    "args",
    [
        ["--client", "curser"],
        ["--client", "all", "--config-path", "ignored.json"],
        ["--config-path", "ambiguous.json"],
    ],
)
def test_doctor_rejects_bad_targets_before_validation(
    configured_clients, monkeypatch, args, env_key
):
    if env_key:
        monkeypatch.setenv("FINVIZ_API_KEY", "env-key")
    else:
        monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    validate = Mock(return_value=(True, "accepted"))
    monkeypatch.setattr(cli, "validate_finviz_key", validate)
    assert cli.main(["doctor", *args]) == 1
    validate.assert_not_called()


def test_doctor_checks_explicit_config_even_with_env_key(
    configured_clients, monkeypatch
):
    monkeypatch.setenv("FINVIZ_API_KEY", "env-key")
    validate = Mock(return_value=(True, "accepted"))
    monkeypatch.setattr(cli, "validate_finviz_key", validate)
    path = configured_clients["cursor"]
    args = ["doctor", "--client", "cursor", "--config-path", str(path)]
    assert cli.main(args) == 0
    validate.assert_called_once_with("synthetic-key")
    path.write_text("{invalid", encoding="utf-8")
    assert cli.main(args) == 1
    assert validate.call_count == 1
    assert cli.main(["doctor"]) == 0
    validate.assert_called_with("env-key")


def test_setup_writes_config_backup_and_permissions(tmp_path, monkeypatch, capsys):
    path = tmp_path / "claude_desktop_config.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "other": {"command": "other"},
                    "finviz": {"env": {"OTHER": "keep"}},
                }
            }
        ),
        encoding="utf-8",
    )
    path.chmod(0o644)
    monkeypatch.setattr(cli, "resolve_server_command", lambda: ("/bin/server", []))
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "claude-desktop",
            "--config-path",
            str(path),
            "--api-key",
            "synthetic-secret-key",
            "--skip-validation",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "synthetic-secret-key" not in captured.out + captured.err
    data = _read(path)
    assert data["mcpServers"]["other"] == {"command": "other"}
    entry = data["mcpServers"]["finviz"]
    assert entry["env"]["FINVIZ_API_KEY"] == "synthetic-secret-key"
    assert entry["env"]["OTHER"] == "keep"
    assert entry["command"] == "/bin/server"
    backups = list(tmp_path.glob("claude_desktop_config.json.bak-*"))
    assert len(backups) == 1
    if os.name != "nt":
        # Windows chmod only toggles the read-only bit; POSIX modes are
        # verified on Linux and macOS.
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600


def test_setup_dry_run_does_not_write_or_validate(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    monkeypatch.setattr(
        cli,
        "validate_finviz_key",
        Mock(side_effect=AssertionError("dry-run must not call Finviz")),
    )
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--api-key",
            "synthetic-secret-key",
            "--dry-run",
        ]
    )
    assert exit_code == 0
    assert not path.exists()
    assert "DRY-RUN" in capsys.readouterr().out


def test_setup_validation_failure_does_not_write(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(cli, "validate_finviz_key", lambda key: (False, "rejected"))
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--api-key",
            "synthetic-secret-key",
        ]
    )
    assert exit_code == 1
    assert not path.exists()


def test_setup_rejects_invalid_existing_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{invalid", encoding="utf-8")
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--api-key",
            "synthetic-secret-key",
            "--skip-validation",
        ]
    )
    assert exit_code == 1
    assert path.read_text(encoding="utf-8") == "{invalid"


def test_setup_missing_key_returns_error(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=EOFError))
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--skip-validation",
        ]
    )
    assert exit_code == 1
    assert not path.exists()
    assert "FINVIZ_API_KEY" in capsys.readouterr().err


def test_doctor_missing_key(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.delenv("EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(
        cli,
        "default_client_paths",
        lambda: {name: tmp_path / name for name in cli.CLIENT_NAMES},
    )
    exit_code = cli.main(["doctor", "--skip-validation"])
    output = capsys.readouterr().out
    assert exit_code == 1
    assert "FINVIZ_API_KEY is not configured" in output
    assert "EDGAR_USER_AGENT is not set" in output


def test_doctor_reads_key_from_config_and_validates(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {"mcpServers": {"finviz": {"env": {"FINVIZ_API_KEY": "synthetic-key"}}}}
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setenv("EDGAR_USER_AGENT", "Synthetic User test@example.com")
    monkeypatch.setattr(cli, "validate_finviz_key", lambda key: (True, "accepted"))
    exit_code = cli.main(
        [
            "doctor",
            "--client",
            "claude-desktop",
            "--config-path",
            str(path),
        ]
    )
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "configured" in output
    assert "accepted" in output
    assert "synthetic-key" not in output


def test_doctor_validation_failure_returns_nonzero(monkeypatch, capsys):
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-key")
    monkeypatch.setattr(cli, "validate_finviz_key", lambda key: (False, "rejected"))
    exit_code = cli.main(["doctor"])
    assert exit_code == 1
    assert "FAIL" in capsys.readouterr().out


def test_uninstall_removes_only_finviz_entry(tmp_path, capsys):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "other": {"command": "other"},
                    "finviz": {"command": "finviz"},
                }
            }
        ),
        encoding="utf-8",
    )
    exit_code = cli.main(
        [
            "uninstall",
            "--client",
            "cursor",
            "--config-path",
            str(path),
        ]
    )
    assert exit_code == 0
    data = _read(path)
    assert "finviz" not in data["mcpServers"]
    assert data["mcpServers"]["other"] == {"command": "other"}
    assert "Removed finviz" in capsys.readouterr().out


def test_uninstall_dry_run_and_missing_entry(tmp_path, capsys):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    assert (
        cli.main(
            [
                "uninstall",
                "--client",
                "cursor",
                "--config-path",
                str(path),
                "--dry-run",
            ]
        )
        == 0
    )
    assert "DRY-RUN" in capsys.readouterr().out
    assert (
        cli.main(["uninstall", "--client", "cursor", "--config-path", str(path)]) == 0
    )
    assert "No finviz entry" in capsys.readouterr().out


def test_validate_finviz_key_paths(monkeypatch):
    fake_client = Mock()
    fake_client.get_stock_fundamentals.return_value = {"price": 100.0}
    monkeypatch.setattr(
        "src.finviz_client.base.FinvizClient", Mock(return_value=fake_client)
    )
    assert cli.validate_finviz_key("synthetic-key")[0] is True

    fake_client.get_stock_fundamentals.return_value = None
    assert cli.validate_finviz_key("synthetic-key")[0] is False

    fake_client.get_stock_fundamentals.side_effect = FinvizAuthenticationError(
        "rejected synthetic-key"
    )
    ok, message = cli.validate_finviz_key("synthetic-key")
    assert ok is False
    assert "synthetic-key" not in message


def test_select_clients_and_config_path_errors(tmp_path):
    paths = {name: tmp_path / name for name in cli.CLIENT_NAMES}
    assert cli._select_clients("auto", paths) == ["claude-desktop"]
    paths["cursor"].write_text("{}", encoding="utf-8")
    assert cli._select_clients("auto", paths) == ["cursor"]
    assert cli._select_clients("all", paths) == list(cli.CLIENT_NAMES)
    try:
        cli._select_clients("bad-client", paths)
    except ValueError as exc:
        assert "Unknown client" in str(exc)
    else:
        raise AssertionError("expected ValueError")
    try:
        cli._select_clients(",", paths)
    except ValueError as exc:
        assert "At least one client" in str(exc)
    else:
        raise AssertionError("expected ValueError for empty client list")
    assert (
        cli.main(["setup", "--client", "all", "--config-path", str(tmp_path / "x")])
        == 1
    )


def test_main_defaults_to_mcp_server(monkeypatch):
    from src import server as server_module

    called = []
    monkeypatch.setattr(server_module, "cli_main", lambda: called.append(True))
    assert cli.main([]) == 0
    assert called == [True]


def test_setup_preserves_custom_fields_and_warns_on_replacement(
    tmp_path, monkeypatch, capsys
):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "finviz": {
                        "command": "uvx",
                        "args": ["old"],
                        "cwd": "/custom/path",
                        "disabled": True,
                        "env": {"OTHER": "keep"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "resolve_server_command", lambda: ("/bin/server", []))
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--api-key",
            "synthetic-secret-key",
            "--skip-validation",
        ]
    )
    assert exit_code == 0
    entry = _read(path)["mcpServers"]["finviz"]
    assert entry["command"] == "/bin/server"
    assert entry["args"] == []
    assert entry["cwd"] == "/custom/path"
    assert entry["disabled"] is True
    assert entry["env"]["OTHER"] == "keep"
    assert "replacing existing command/args" in capsys.readouterr().out


def test_setup_cancel_is_distinct_from_missing_key(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", Mock(side_effect=KeyboardInterrupt))
    exit_code = cli.main(
        [
            "setup",
            "--client",
            "cursor",
            "--config-path",
            str(path),
            "--skip-validation",
        ]
    )
    assert exit_code == 1
    assert "Setup cancelled" in capsys.readouterr().err


def test_doctor_reports_malformed_config(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    path.write_text("{invalid", encoding="utf-8")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr(
        cli,
        "default_client_paths",
        lambda: {name: path for name in cli.CLIENT_NAMES},
    )
    exit_code = cli.main(["doctor", "--skip-validation"])
    output = capsys.readouterr().out
    assert exit_code == 1
    assert "Config error" in output and "Invalid JSON" in output


def test_serve_help_does_not_start_server(monkeypatch, capsys):
    from src import server as server_module

    called = []
    monkeypatch.setattr(server_module, "cli_main", lambda: called.append(True))
    try:
        cli.main(["serve", "--help"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("expected SystemExit for --help")
    assert called == []
    assert "usage:" in capsys.readouterr().out


def test_serve_and_run_start_server(monkeypatch):
    from src import server as server_module

    called = []
    monkeypatch.setattr(server_module, "cli_main", lambda: called.append(True))
    assert cli.main(["serve"]) == 0
    assert cli.main(["run"]) == 0
    assert called == [True, True]


def test_module_fallback_entry_includes_cwd(monkeypatch):
    import sys

    monkeypatch.setattr(
        cli, "resolve_server_command", lambda: (sys.executable, ["-m", "src.server"])
    )
    entry = cli.build_server_entry("synthetic-key")
    assert entry["command"] == sys.executable
    assert entry["args"] == ["-m", "src.server"]
    assert entry["cwd"]


@pytest.mark.parametrize("year", ["2025", "2099"])
def test_write_json_config_prunes_old_backups(tmp_path, year):
    path = tmp_path / "config.json"
    path.write_text('{"restored": true}', encoding="utf-8")
    os.utime(path, (1, 1))
    manual = tmp_path / "config.json.bak-manual"
    manual.write_text("keep", encoding="utf-8")
    os.utime(manual, (2, 2))
    previous = [tmp_path / f"config.json.bak-{year}0101000000{i:06d}" for i in range(5)]
    for i, item in enumerate(previous):
        item.write_text("{}", encoding="utf-8")
        os.utime(item, (10 + i, 10 + i))

    backup = cli._write_json_config(path, {"mcpServers": {}})
    assert _read(backup) == {"restored": True}
    assert manual.read_text(encoding="utf-8") == "keep"
    assert set(tmp_path.glob("config.json.bak-*")) == {manual, backup, *previous[1:]}


def test_backup_failure_keeps_original_and_no_partial_copy(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"unchanged": true}', encoding="utf-8")
    monkeypatch.setattr(
        cli.shutil, "copyfileobj", Mock(side_effect=OSError("disk full"))
    )
    with pytest.raises(OSError, match="disk full"):
        cli._write_json_config(path, {"mcpServers": {}})
    assert _read(path) == {"unchanged": True}
    assert list(tmp_path.iterdir()) == [path]


def test_setup_and_uninstall_preserve_config_symlink(tmp_path, monkeypatch):
    target = tmp_path / "shared" / "settings.json"
    target.parent.mkdir()
    target.write_text('{"other": true}', encoding="utf-8")
    link = tmp_path / "config.json"
    try:
        link.symlink_to(target.relative_to(tmp_path))
    except OSError:
        pytest.skip("Platform does not allow symlinks")
    monkeypatch.setattr(cli, "resolve_server_command", lambda: ("/bin/server", []))
    args = ["--client", "cursor", "--config-path", str(link)]

    assert cli.main(["setup", *args, "--api-key", "test", "--skip-validation"]) == 0
    assert link.is_symlink()
    installed = _read(target)
    assert "finviz" in installed["mcpServers"]
    (backup,) = target.parent.glob("settings.json.bak-*")
    assert _read(backup) == {"other": True}

    assert cli.main(["uninstall", *args]) == 0
    assert link.is_symlink()
    assert _read(target) == {"other": True, "mcpServers": {}}
    (second,) = set(target.parent.glob("settings.json.bak-*")) - {backup}
    assert _read(second) == installed


@pytest.mark.parametrize("command", [["setup", "--skip-validation"], ["uninstall"]])
def test_reject_dangling_config_symlink(tmp_path, monkeypatch, command):
    link = tmp_path / "config.json"
    try:
        link.symlink_to("missing.json")
    except OSError:
        pytest.skip("Platform does not allow symlinks")
    monkeypatch.setenv("FINVIZ_API_KEY", "test")
    assert cli.main([*command, "--client", "cursor", "--config-path", str(link)]) == 1
    assert link.is_symlink()
    assert list(tmp_path.iterdir()) == [link]
