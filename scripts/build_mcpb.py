"""Build a Claude Desktop extension from the checkout, without user settings."""

import hashlib
import json
import os
import subprocess
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_bundle(root: Path, output: Path) -> Path:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    desktop = root / "desktop"
    manifest = json.loads((desktop / "manifest.json.in").read_bytes())
    manifest["version"] = project["version"]
    manifest["compatibility"]["runtimes"] = {"python": project["requires-python"]}

    # uv runs main.py directly. Keep only the runtime metadata, with no
    # setuptools build step, dev extras, README or implicit project install.
    keys = ("name", "version", "requires-python", "dependencies")
    metadata = "".join(f"{key} = {json.dumps(project[key])}\n" for key in keys)
    files = {
        "pyproject.toml": "[project]\n" + metadata,
        "manifest.json": json.dumps(manifest, indent=2) + "\n",
    }
    # An allowlist avoids packaging untracked local helpers, .env or caches.
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "src/*.py"], cwd=root
    )
    paths = {name for name in tracked.decode().split("\0") if name}
    if not {"src/__init__.py", "src/server.py"} <= paths:
        raise ValueError("Missing server source. Build from a Git checkout.")
    sources = {name: root / name for name in paths}
    sources.update({"main.py": desktop / "main.py", "LICENSE": root / "LICENSE"})
    for name, source in sources.items():
        if source.resolve() != source.absolute():
            raise ValueError(f"Refusing to bundle symlink: {name}")
        files[name] = source.read_text(encoding="utf-8")

    output.mkdir(parents=True, exist_ok=True)
    bundle = output / f"{manifest['name']}-{manifest['version']}.mcpb"
    with zipfile.ZipFile(bundle, "w") as archive:
        for name, contents in sorted(files.items()):
            info = zipfile.ZipInfo(name)  # Fixed timestamp, independent of checkout.
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, contents, compress_type=zipfile.ZIP_DEFLATED)
    return bundle


if __name__ == "__main__":
    path = build_bundle(ROOT, ROOT / "build" / "mcpb")
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"{checksum}  {path.name}")
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            print(f"**{path.name}** SHA-256 `{checksum}`", file=stream)
