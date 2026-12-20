"""Documented CLI commands must match the CLI --help output."""

from scripts.check_documented_cli import (
    check,
    documented_commands,
    parse_flags,
    parse_subcommands,
)


def test_documented_cli_matches_help():
    assert check() == []


def test_documented_commands_only_reads_code_fences(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(
        "finviz-mcp-server setup --dry-run\n"
        "```bash\n"
        "finviz-mcp-server setup --dry-run\n"
        "```\n"
        "`finviz-mcp-server setup`\n",
        encoding="utf-8",
    )
    assert documented_commands(path) == ["finviz-mcp-server setup --dry-run"]


def test_check_reports_unknown_command_and_flag(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(
        "```bash\n"
        "finviz-mcp-server bogus\n"
        "finviz-mcp-server setup --not-a-flag\n"
        "```\n",
        encoding="utf-8",
    )
    errors = check(docs=[path])
    assert any("unknown subcommand 'bogus'" in error for error in errors)
    assert any("unknown flag '--not-a-flag'" in error for error in errors)


def test_parse_help_helpers():
    main_help = "usage: finviz-mcp-server [-h] {setup,doctor,serve,run,uninstall} ..."
    assert parse_subcommands(main_help) == [
        "setup",
        "doctor",
        "serve",
        "run",
        "uninstall",
    ]
    flags = parse_flags("  -h, --help\n  --client CLIENT\n  --dry-run\n")
    assert flags == ["--client", "--dry-run", "--help"]


def test_missing_client_and_incompatible_skill_target(tmp_path):
    doc = tmp_path / "example.md"
    doc.write_text(
        "```bash\n"
        "finviz-mcp-server install-skill --dry-run\n"
        "finviz-mcp-server setup --client cursor --with-skill --free\n"
        "```\n",
        encoding="utf-8",
    )
    errors = check(docs=[doc])
    assert any("invalid arguments" in error for error in errors)
    assert any("--with-skill requires" in error for error in errors)


def test_release_checks_work_without_a_key(tmp_path, monkeypatch):
    import shlex

    from scripts.check_documented_cli import RELEASE_GUIDE
    from src.cli import main

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    steps = [shlex.split(line)[1:] for line in documented_commands(RELEASE_GUIDE)]
    assert [step[0] for step in steps] == ["--help", "setup", "doctor", "install-skill"]
    for args in steps[1:]:
        if args[0] == "install-skill":
            assert "--dry-run" in args
        else:
            assert "--free" in args
            index = args.index("--config-path") + 1
            assert args[index] == "$check_dir/client.json"
            args[index] = str(tmp_path / "client.json")
        assert main(args) == 0
    assert (tmp_path / "client.json").is_file()
    assert not (tmp_path / ".agents").exists()
    assert (
        "python scripts/check_mcpb.py finviz-mcp-server-1.0.2.mcpb"
        in RELEASE_GUIDE.read_text(encoding="utf-8")
    )
