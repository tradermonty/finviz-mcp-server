"""Build the official MCP Registry manifest from the verified PyPI distributions."""

import json
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def metadata(archive: Path) -> bytes:
    """Read only the root package metadata, without extracting either archive."""
    if archive.suffix == ".whl":
        with zipfile.ZipFile(archive) as wheel:
            (info,) = [p for p in wheel.namelist() if p.endswith(".dist-info/METADATA")]
            return wheel.read(info)
    with tarfile.open(archive, "r:gz") as sdist:
        (name,) = [
            p for p in sdist.getnames() if p.count("/") == 1 and p.endswith("/PKG-INFO")
        ]
        stream = sdist.extractfile(name)
        if stream is None:
            raise ValueError(f"Missing PKG-INFO in {archive.name}")
        return stream.read()


def build_manifest(root: Path) -> dict:
    project = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]
    server = json.loads((root / "server.json.in").read_text("utf-8"))
    (package,) = server["packages"]
    if project["name"] != package["identifier"]:
        raise ValueError("Registry identifier differs from the PyPI project name")

    version = project["version"]
    marker = f'<!-- mcp-name: {server["name"]} -->'
    for pattern in ("*.whl", "*.tar.gz"):
        files = list((root / "dist").glob(pattern))
        if len(files) != 1:
            raise ValueError(f"Expected exactly one dist/{pattern}, found {len(files)}")
        archive = files[0]
        info = BytesParser().parsebytes(metadata(archive))
        if info["Name"] != project["name"] or info["Version"] != version:
            raise ValueError(f"Unexpected project name or version in {archive.name}")
        if marker not in info.get_payload(decode=True).decode("utf-8").splitlines():
            raise ValueError(f"Missing Registry ownership marker in {archive.name}")

    server["version"] = package["version"] = version
    return server


if __name__ == "__main__":
    manifest = build_manifest(ROOT)
    output = ROOT / "build" / "mcp" / "server.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f'Prepared {manifest["name"]}@{manifest["version"]} in {output}')
