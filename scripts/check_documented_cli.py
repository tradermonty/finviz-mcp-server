#!/usr/bin/env python3
"""Compare documented CLI commands with the CLI's own --help output.

Run from a checkout: ``python scripts/check_documented_cli.py``.
Exit code 0 means every documented subcommand and flag exists and every CLI
subcommand is covered by ``docs/cli.md``.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable, List, Sequence

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

PROGRAM = "finviz-mcp-server"
RELEASE_GUIDE = ROOT / "docs" / "dev" / "release-readiness-1.0.2.md"
DOCS = (
    RELEASE_GUIDE,
    ROOT / "docs" / "cli.md",
    ROOT / "README.md",
    ROOT / "README_ja.md",
    ROOT / "docs" / "setup.md",
    ROOT / "docs" / "development_guide.md",
)
ALIASES = {"run"}

HelpRunner = Callable[[Sequence[str]], str]


def run_help(args: Sequence[str]) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "src.cli", *args, "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout


def parse_subcommands(main_help: str) -> List[str]:
    match = re.search(r"\{([a-z0-9,\-]+)\}", main_help)
    if not match:
        return []
    return [item for item in match.group(1).split(",") if item]


def parse_flags(help_text: str) -> List[str]:
    flags = set()
    for line in help_text.splitlines():
        match = re.match(r"^\s+(?:-\w,\s+)?(--[a-z0-9-]+)", line)
        if match:
            flags.add(match.group(1))
    return sorted(flags)


def documented_commands(path: Path) -> List[str]:
    """Return command lines that start with the CLI program inside code fences."""
    commands: List[str] = []
    in_code = False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code and stripped.startswith(PROGRAM + " "):
            commands.append(stripped)
    return commands


def check(
    docs: Iterable[Path] = DOCS,
    help_runner: HelpRunner = run_help,
    cli_reference: Path = ROOT / "docs" / "cli.md",
) -> List[str]:
    from src.cli import build_parser

    parser = build_parser()
    errors: List[str] = []
    main_help = help_runner(())
    subcommands = parse_subcommands(main_help)
    if not subcommands:
        return ["Could not parse subcommands from finviz-mcp-server --help"]
    top_flags = parse_flags(main_help)
    flags_by_command = {name: parse_flags(help_runner((name,))) for name in subcommands}

    for path in docs:
        for command in documented_commands(path):
            tokens = shlex.split(command)[1:]
            if tokens in (["--help"], ["-h"]):
                continue
            subcommand = tokens[0]
            if subcommand not in subcommands:
                errors.append(
                    f"{path.name}: unknown subcommand '{subcommand}' in: {command}"
                )
                continue
            known = set(flags_by_command[subcommand]) | set(top_flags)
            before = len(errors)
            for token in tokens[1:]:
                if token.startswith("--"):
                    flag = token.split("=", 1)[0]
                    if flag not in known:
                        errors.append(
                            f"{path.name}: unknown flag '{flag}' for '{subcommand}' in: {command}"
                        )

            if len(errors) != before:
                continue
            # Parse without dispatching commands or modifying client settings.
            try:
                parsed = parser.parse_args(tokens)
            except SystemExit as exc:
                if exc.code:
                    errors.append(f"{path.name}: invalid arguments in: {command}")
                continue
            if (
                getattr(parsed, "with_skill", False)
                and parsed.client.strip().lower() != "claude-code"
            ):
                errors.append(
                    f"{path.name}: --with-skill requires --client claude-code"
                )

    reference_text = cli_reference.read_text(encoding="utf-8")
    for name in subcommands:
        if name in ALIASES:
            continue
        if f"`{name}`" not in reference_text:
            errors.append(
                f"{cli_reference.name}: missing reference for subcommand '{name}'"
            )
    return errors


def main() -> int:
    errors = check()
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print("Documented CLI commands match --help output.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
