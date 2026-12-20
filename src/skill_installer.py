"""Install the bundled Markdown skill without contacting a provider or a client."""

from pathlib import Path
from tempfile import TemporaryDirectory

SKILL_CLIENTS = {"claude-code": ".claude", "codex": ".agents"}
# The wheel and checkout both place skills/ next to src/. Never resolve a
# generic "skills" import via sys.path or copy arbitrary files from a checkout.
BUNDLE = Path(__file__).resolve().parents[1] / "skills" / "finviz-mcp"
FILES = (
    "SKILL.md",
    "references/tool-selection.md",
    "references/screening-workflows.md",
    "references/filter-codes.md",
    "references/free-vs-elite.md",
    "references/troubleshooting.md",
)


def _matches(target: Path, files: dict[str, bytes]) -> bool:
    """Treat a partial, customized, or linked installation as user-owned."""
    refs = target / "references"
    if not target.is_dir() or refs.is_symlink() or not refs.is_dir():
        return False
    if set(target.iterdir()) != {target / "SKILL.md", refs}:
        return False
    if {p.name for p in refs.iterdir()} != {
        Path(name).name for name in files if name.startswith("references/")
    }:
        return False
    for name, expected in files.items():
        path = target / name
        if (
            path.is_symlink()
            or not path.is_file()
            or path.stat().st_size != len(expected)
        ):
            return False
        if path.read_bytes() != expected:
            return False
    return True


def install_skill(
    client: str, *, dry_run: bool, config_path: Path | None = None
) -> str:
    """Return a status message. Existing content is never merged or deleted."""
    root = Path.home() / SKILL_CLIENTS[client]
    target = root / "skills" / "finviz-mcp"
    for path in (root, target.parent, target):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"Expected a regular directory at {path}")
    if config_path is not None:
        config, destination = config_path.resolve(), target.resolve()
        if config.is_relative_to(destination) or destination.is_relative_to(config):
            raise ValueError(
                "Use separate paths for the MCP config and skill directory"
            )

    if BUNDLE.is_symlink() or BUNDLE.parent.is_symlink():
        raise ValueError("Expected a regular bundled skill directory")
    files = {}
    for name in FILES:
        source = BUNDLE / name
        if source.is_symlink() or not source.is_file() or source.parent.is_symlink():
            raise ValueError(f"Missing or invalid bundled skill file: {name}")
        files[name] = source.read_bytes()
    if target.exists():
        if not _matches(target, files):
            raise ValueError(
                f"Existing skill differs at {target}. Move it outside the skills "
                "directory before reinstalling."
            )
        return f"[OK] Identical skill already installed at {target}"
    if dry_run:
        return f"[DRY-RUN] Would install skill at {target}"

    # Publish the complete directory on the same filesystem in a single rename.
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".finviz-") as tmp:
        staged = Path(tmp) / "finviz-mcp"
        (staged / "references").mkdir(parents=True)
        for name, content in files.items():
            (staged / name).write_bytes(content)
        staged.rename(target)
    return f"[OK] Installed skill at {target}"
