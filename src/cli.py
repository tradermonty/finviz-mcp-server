"""Configure clients, install the skill, or run Finviz MCP Server."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, NoReturn, Optional, Sequence, Tuple

from dotenv import load_dotenv

from .skill_installer import SKILL_CLIENTS, install_skill
from .utils.diagnostics import sanitize_diagnostics

CLIENT_NAMES = ("claude-desktop", "claude-code", "cursor", "windsurf")


def default_client_paths() -> Dict[str, Path]:
    """Return conventional MCP client configuration paths."""
    home = Path.home()
    if sys.platform == "darwin":
        claude_desktop = (
            home
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json"
        )
    elif os.name == "nt":
        appdata = Path(os.getenv("APPDATA") or home)
        claude_desktop = appdata / "Claude" / "claude_desktop_config.json"
    else:
        claude_desktop = home / ".config" / "Claude" / "claude_desktop_config.json"
    return {
        "claude-desktop": claude_desktop,
        "claude-code": home / ".claude.json",
        "cursor": home / ".cursor" / "mcp.json",
        "windsurf": home / ".codeium" / "windsurf" / "mcp_config.json",
    }


def resolve_server_command() -> Tuple[str, List[str]]:
    """Resolve the command used by MCP clients to start this server."""
    script = shutil.which("finviz-mcp-server")
    if script:
        return script, []
    return sys.executable, ["-m", "src.server"]


def _module_fallback_cwd() -> Optional[Path]:
    root = Path(__file__).resolve().parents[1]
    if (root / "src" / "server.py").exists():
        return root
    return None


def load_json_config(path: Path) -> Dict[str, Any]:
    """Load a JSON object from *path*, returning an empty mapping if absent."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def _config_target(path: Path) -> Path:
    """Replace the actual config atomically without severing a user's symlink."""
    if not path.is_symlink():
        return path
    try:
        return path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Cannot resolve config symlink: {path}") from exc


def _backup_config(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    # Never overwrite another backup or expose credentials during the copy.
    with path.open("rb") as source:
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as target:
                shutil.copyfileobj(source, target)
        except OSError:
            backup.unlink(missing_ok=True)
            raise
    return backup


def _prune_backups(path: Path, current: Path, keep: int = 5) -> None:
    # Only rotate our timestamped backups. Copied file mtimes can be misleading
    # after a restore, and the current backup must survive even a clock rollback.
    pattern = re.compile(rf"{re.escape(path.name)}\.bak-[0-9]{{20}}")
    try:
        previous = [
            item
            for item in path.parent.iterdir()
            if item != current
            and pattern.fullmatch(item.name)
            and not item.is_symlink()
            and item.is_file()
        ]
    except OSError:
        return
    for old in sorted(previous, reverse=True)[keep - 1 :]:
        try:
            old.unlink()
        except OSError:
            pass


def _write_json_config(path: Path, data: Dict[str, Any]) -> Optional[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = _backup_config(path) if path.exists() else None
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        try:
            os.chmod(temp_path, 0o600)
        except OSError:
            pass
        temp_path.replace(path)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    if backup:
        _prune_backups(path, backup)
    return backup


def build_server_entry(
    api_key: Optional[str], existing: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Build the MCP server entry, preserving unrelated existing fields."""
    entry: Dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    if entry.get("type", "stdio") != "stdio" or "url" in entry or "serverUrl" in entry:
        raise ValueError("Cannot overwrite a remote finviz entry with a stdio command")
    env: Dict[str, Any] = {}
    if isinstance(existing, dict) and isinstance(existing.get("env"), dict):
        env.update(existing["env"])
    if api_key is not None:
        env["FINVIZ_API_KEY"] = api_key
    env["MCP_TRANSPORT"] = "stdio"
    command, args = resolve_server_command()
    entry["command"] = command
    entry["args"] = args
    entry["env"] = env
    if (
        command == sys.executable
        and args == ["-m", "src.server"]
        and "cwd" not in entry
    ):
        fallback_cwd = _module_fallback_cwd()
        if fallback_cwd is not None:
            entry["cwd"] = str(fallback_cwd)
    return entry


def merge_mcp_server_config(
    path: Path, api_key: Optional[str], *, dry_run: bool = False
) -> Tuple[Dict[str, Any], Optional[Path], Dict[str, Any]]:
    """Merge the Finviz server entry into *path* and write it atomically."""
    path = _config_target(path)
    data = load_json_config(path)
    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
        data["mcpServers"] = servers
    if not isinstance(servers, dict):
        raise ValueError(f"Expected mcpServers to be a JSON object in {path}")
    existing = servers.get("finviz")
    if existing is not None and not isinstance(existing, dict):
        raise ValueError(f"Existing mcpServers.finviz entry in {path} is not an object")
    entry = build_server_entry(api_key, existing)
    if existing and any(
        existing.get(field) is not None and existing[field] != entry[field]
        for field in ("command", "args")
    ):
        print(
            f"[WARN] {path}: replacing existing command/args. Custom cwd is preserved."
        )
    servers["finviz"] = entry
    backup = None if dry_run else _write_json_config(path, data)
    return data, backup, entry


def remove_mcp_server_config(
    path: Path, *, dry_run: bool = False
) -> Tuple[bool, Optional[Path]]:
    """Remove the Finviz entry from *path* if present."""
    path = _config_target(path)
    data = load_json_config(path)
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or "finviz" not in servers:
        return False, None
    del servers["finviz"]
    backup = None if dry_run else _write_json_config(path, data)
    return True, backup


def validate_finviz_key(api_key: str) -> Tuple[bool, str]:
    """Validate a Finviz Elite key with a live fundamentals request."""
    # The provider module loads .env at import. Keep install-skill offline
    # and independent of provider settings.
    from .finviz_client.base import FinvizClient

    try:
        client = FinvizClient(api_key=api_key)
        client.rate_limit_delay = 0
        data = client.get_stock_fundamentals("AAPL", ["price"])
    except Exception as exc:
        return False, sanitize_diagnostics(str(exc), (api_key,))
    if isinstance(data, dict) and data.get("price") is not None:
        return True, "Finviz API accepted the key."
    return (
        False,
        "Finviz returned no price data for AAPL; verify the key and Elite subscription.",
    )


def _select_clients(value: str, paths: Dict[str, Path]) -> List[str]:
    normalized = value.strip().lower()
    if normalized == "auto":
        existing = [
            name
            for name in CLIENT_NAMES
            if paths[name].exists() or paths[name].is_symlink()
        ]
        return existing or ["claude-desktop"]
    if normalized == "all":
        return list(CLIENT_NAMES)
    selected = [item.strip() for item in normalized.split(",")]
    if not all(selected):
        raise ValueError(
            "At least one client must be specified. Empty names are not allowed."
        )
    if any(item not in CLIENT_NAMES for item in selected):
        raise ValueError(
            f"Unknown client. Choose from {', '.join(CLIENT_NAMES)} or all/auto."
        )
    return list(dict.fromkeys(selected))


def _target_config_paths(
    client_value: str, config_path: Optional[str]
) -> List[Tuple[str, Path]]:
    paths = default_client_paths()
    selected = _select_clients(client_value, paths)
    if config_path is not None:
        if not config_path.strip():
            raise ValueError("--config-path cannot be empty")
        if len(selected) != 1:
            raise ValueError("--config-path requires a single --client")
        try:
            path = Path(config_path).expanduser()
        except RuntimeError as exc:
            raise ValueError(
                "Cannot expand the home directory in --config-path"
            ) from exc
        return [(selected[0], path)]
    return [(name, paths[name]) for name in selected]


def _resolve_setup_api_key(args: argparse.Namespace) -> Optional[str]:
    key = (args.api_key or os.getenv("FINVIZ_API_KEY") or "").strip()
    if key:
        return key
    try:
        key = getpass.getpass("Finviz Elite API key: ").strip()
    except EOFError:
        return None
    return key or None


def run_setup(args: argparse.Namespace) -> int:
    """Implement the `setup` subcommand."""
    if args.with_skill and args.client.strip().lower() != "claude-code":
        print("Error: --with-skill requires --client claude-code", file=sys.stderr)
        return 1
    load_dotenv()
    try:
        targets = _target_config_paths(args.client, args.config_path)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        api_key = None if args.free else _resolve_setup_api_key(args)
    except KeyboardInterrupt:
        print("Setup cancelled.", file=sys.stderr)
        return 1
    if not args.free and not api_key:
        print(
            "Error: FINVIZ_API_KEY is required. Set it in the environment or pass --api-key.",
            file=sys.stderr,
        )
        return 1

    if api_key is None:
        print("[SKIP] Free setup: use build_finviz_screener_url for browser results.")
    elif args.dry_run:
        print("[SKIP] Finviz API validation skipped (dry-run)")
    elif not args.skip_validation:
        ok, message = validate_finviz_key(api_key)
        print(f"[{'OK' if ok else 'FAIL'}] Finviz API validation: {message}")
        if not ok:
            return 1
    else:
        print("[SKIP] Finviz API validation skipped")

    exit_code = 0
    for client_name, path in targets:
        try:
            # Validate the config first. A conflicting skill must not cause a
            # config rewrite, API key change, or backup rotation.
            data, backup, entry = merge_mcp_server_config(
                path, api_key, dry_run=args.dry_run or args.with_skill
            )
            if args.with_skill:
                print(
                    install_skill(client_name, dry_run=args.dry_run, config_path=path)
                )
                if not args.dry_run:
                    backup = _write_json_config(_config_target(path), data)
            if args.dry_run:
                print(f"[DRY-RUN] Would update {client_name} config: {path}")
                continue
            print(f"[OK] Updated {client_name} config: {path}")
            print(
                f"     command: {entry['command']} {' '.join(entry['args'])}".rstrip()
            )
            if args.free and entry["env"].get("FINVIZ_API_KEY"):
                print("[INFO] Existing Elite key preserved.")
            if backup:
                print(f"     backup: {backup}")
        except (OSError, ValueError) as exc:
            print(f"[FAIL] {client_name} ({path}): {exc}", file=sys.stderr)
            exit_code = 1
    if not args.dry_run and not exit_code:
        print("Restart your MCP client to load the updated configuration.")
    return exit_code


def run_uninstall(args: argparse.Namespace) -> int:
    """Implement the `uninstall` subcommand."""
    try:
        targets = _target_config_paths(args.client, args.config_path)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    exit_code = 0
    for client_name, path in targets:
        try:
            removed, backup = remove_mcp_server_config(path, dry_run=args.dry_run)
            if args.dry_run:
                action = "Would remove finviz from" if removed else "No finviz entry in"
                print(f"[DRY-RUN] {action} {client_name} config: {path}")
                continue
            if removed:
                print(f"[OK] Removed finviz from {client_name} config: {path}")
                if backup:
                    print(f"     backup: {backup}")
            else:
                print(f"[INFO] No finviz entry found in {client_name} config: {path}")
        except (OSError, ValueError) as exc:
            print(f"[FAIL] {client_name} ({path}): {exc}", file=sys.stderr)
            exit_code = 1
    return exit_code


def _find_key_in_configs(
    paths: Sequence[Path],
) -> Tuple[Optional[str], Optional[str], List[str]]:
    errors: List[str] = []
    for path in paths:
        try:
            data = load_json_config(path)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        servers = data.get("mcpServers")
        if not isinstance(servers, dict):
            continue
        finviz = servers.get("finviz")
        if not isinstance(finviz, dict):
            continue
        env = finviz.get("env")
        if isinstance(env, dict):
            key = env.get("FINVIZ_API_KEY")
            if isinstance(key, str) and key.strip():
                return key.strip(), str(path), errors
    return None, None, errors


def run_doctor(args: argparse.Namespace) -> int:
    """Implement the `doctor` subcommand."""
    load_dotenv()
    print("Finviz MCP Server doctor")
    try:
        targets = _target_config_paths(args.client, args.config_path)
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    exit_code = 0

    if sys.version_info >= (3, 11):
        print(f"[OK] Python {sys.version.split()[0]}")
    else:
        print(f"[FAIL] Python {sys.version.split()[0]} (3.11+ required)")
        exit_code = 1

    if args.free:
        for name, path in targets:
            try:
                config = load_json_config(path)
                servers = config.get("mcpServers")
                entry = servers.get("finviz") if isinstance(servers, dict) else None
                command, expected_args = resolve_server_command()
                if (
                    not isinstance(entry, dict)
                    or entry.get("type", "stdio") != "stdio"
                    or entry.get("command") != command
                    or entry.get("args", []) != expected_args
                    or not isinstance(entry.get("env"), dict)
                    or entry["env"].get("MCP_TRANSPORT") != "stdio"
                    or "url" in entry
                    or "serverUrl" in entry
                ):
                    raise ValueError("Run setup --free to register this installation")
                print(
                    f"[OK] {name}: local stdio configuration for public screener links"
                )
            except (OSError, ValueError) as exc:
                print(f"[FAIL] {name}: {exc}")
                exit_code = 1
        return exit_code

    api_key: Optional[str] = None
    if args.config_path is None and args.client.strip().lower() == "auto":
        api_key = (os.getenv("FINVIZ_API_KEY") or "").strip() or None
    source: Optional[str] = "environment" if api_key else None
    if not api_key:
        api_key, source, config_errors = _find_key_in_configs([p for _, p in targets])
        for error in config_errors:
            print(f"[FAIL] Config error: {error}")
            exit_code = 1

    if api_key:
        print(f"[OK] FINVIZ_API_KEY configured ({source})")
    else:
        print("[FAIL] FINVIZ_API_KEY is not configured")
        exit_code = 1

    if api_key:
        if args.skip_validation:
            print("[SKIP] Finviz API validation skipped")
        else:
            ok, message = validate_finviz_key(api_key)
            print(f"[{'OK' if ok else 'FAIL'}] Finviz API validation: {message}")
            if not ok:
                exit_code = 1

    edgar_user_agent = (os.getenv("EDGAR_USER_AGENT") or "").strip()
    if edgar_user_agent:
        print("[OK] EDGAR_USER_AGENT configured")
    else:
        print("[WARN] EDGAR_USER_AGENT is not set (only needed for EDGAR tools)")

    command, args_list = resolve_server_command()
    print(f"[INFO] Server command: {command} {' '.join(args_list)}".rstrip())
    return exit_code


class _CLIParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse may treat a misplaced API key as a command or an unknown option.
        # Even its "invalid choice" message can contain the bare secret.
        super().error(
            "Invalid arguments. Use --help for usage. Only setup accepts --api-key."
        )


def build_parser() -> argparse.ArgumentParser:
    parser = _CLIParser(
        prog="finviz-mcp-server",
        description="Finviz MCP Server: run the server or configure MCP clients.",
    )
    subparsers = parser.add_subparsers(dest="command")

    setup_parser = subparsers.add_parser(
        "setup", help="configure Finviz MCP in one or more MCP clients"
    )
    setup_parser.add_argument(
        "--client",
        default="auto",
        help="claude-desktop, claude-code, cursor, windsurf, all, auto, or comma-separated",
    )
    setup_parser.add_argument("--config-path", help="override the client config path")
    credentials = setup_parser.add_mutually_exclusive_group()
    credentials.add_argument(
        "--free",
        action="store_true",
        help="configure public screener links without requesting an API key",
    )
    credentials.add_argument(
        "--api-key", help="Finviz Elite API key (prefer env or interactive prompt)"
    )
    setup_parser.add_argument(
        "--skip-validation", action="store_true", help="do not call Finviz to validate"
    )
    setup_parser.add_argument(
        "--dry-run", action="store_true", help="show changes without writing files"
    )

    setup_parser.add_argument(
        "--with-skill",
        action="store_true",
        help="also install the user skill (requires --client claude-code)",
    )

    skill_parser = subparsers.add_parser(
        "install-skill",
        help="install the finviz-mcp skill without changing MCP settings",
    )
    skill_parser.add_argument("--client", choices=tuple(SKILL_CLIENTS), required=True)
    skill_parser.add_argument(
        "--dry-run", action="store_true", help="check destination without writing files"
    )

    doctor_parser = subparsers.add_parser(
        "doctor", help="check Python, credentials, and Finviz connectivity"
    )
    doctor_parser.add_argument(
        "--client",
        default="auto",
        help="inspect the selected client config directly (auto checks the environment first)",
    )
    doctor_parser.add_argument(
        "--free",
        action="store_true",
        help="check local stdio registration without a Finviz API call",
    )
    doctor_parser.add_argument("--config-path", help="override the client config path")
    doctor_parser.add_argument(
        "--skip-validation", action="store_true", help="skip live Finviz validation"
    )

    serve_parser = subparsers.add_parser(
        "serve", aliases=["run"], help="run the stdio/SSE MCP server"
    )
    serve_parser.set_defaults(command="serve")

    uninstall_parser = subparsers.add_parser(
        "uninstall", help="remove Finviz MCP from client configuration"
    )
    uninstall_parser.add_argument(
        "--client", default="auto", help="client(s) to update"
    )
    uninstall_parser.add_argument(
        "--config-path", help="override the client config path"
    )
    uninstall_parser.add_argument(
        "--dry-run", action="store_true", help="show changes without writing files"
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the MCP server by default or dispatch a CLI subcommand."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        from .server import cli_main

        cli_main()
        return 0
    parser = build_parser()
    parsed = parser.parse_args(args_list)
    if parsed.command in {"serve", "run"}:
        from .server import cli_main

        cli_main()
        return 0
    if parsed.command == "setup":
        return run_setup(parsed)
    if parsed.command == "install-skill":
        try:
            print(install_skill(parsed.client, dry_run=parsed.dry_run))
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        return 0
    if parsed.command == "doctor":
        return run_doctor(parsed)
    if parsed.command == "uninstall":
        return run_uninstall(parsed)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
