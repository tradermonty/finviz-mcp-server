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
