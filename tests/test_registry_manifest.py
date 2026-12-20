"""Verify the Registry contract and simulate PyPI distributions offline."""

import io
import json
import shutil
import tarfile
import tomllib
import zipfile

import pytest

from scripts.build_registry_manifest import ROOT, build_manifest

NAME = "io.github.tradermonty/finviz-mcp-server"
MARKER = f"<!-- mcp-name: {NAME} -->"


@pytest.fixture
def project(tmp_path):
    shutil.copy(ROOT / "server.json.in", tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "finviz-mcp-server"\nversion = "2.3.4"\n'
    )
    (tmp_path / "dist").mkdir()
    return tmp_path


def distribution(root, kind, *, name="finviz-mcp-server", version="2.3.4", text=MARKER):
    data = f"Name: {name}\nVersion: {version}\n\n{text}\n".encode()
    if kind == "wheel":
        with zipfile.ZipFile(root / "dist" / "demo.whl", "w") as archive:
            archive.writestr("demo.dist-info/METADATA", data)
    else:
        with tarfile.open(root / "dist" / "demo.tar.gz", "w:gz") as archive:
            entry = tarfile.TarInfo("demo/PKG-INFO")
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))


def test_release_uses_both_verified_distributions(project, monkeypatch):
    actual = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert MARKER in (ROOT / actual["readme"]).read_text().splitlines()
    monkeypatch.setenv("FINVIZ_API_KEY", "private-test-key")
    monkeypatch.setenv("EDGAR_USER_AGENT", "private-test-email")
    distribution(project, "wheel")
    distribution(project, "sdist")
    server = build_manifest(project)
    assert server["name"] == NAME
    assert server["repository"]["url"] == actual["urls"]["Repository"]
    assert 0 < len(server["description"]) <= 100
    assert "remotes" not in server
    (package,) = server["packages"]
    assert package["version"] == server["version"] == "2.3.4"
    assert package["identifier"] == actual["name"]
    assert package["identifier"] in actual["scripts"]
    assert package["registryType"] == "pypi"
    assert package["runtimeHint"] == "uvx"
    assert package["transport"] == {"type": "stdio"}
    env = {item["name"]: item for item in package["environmentVariables"]}
    assert env.pop("MCP_TRANSPORT")["value"] == "stdio"
    assert set(env) == {"FINVIZ_API_KEY", "EDGAR_USER_AGENT"}
    for item in env.values():
        assert item["isSecret"] and not item.get("isRequired")
        assert "value" not in item and "default" not in item
    assert "private-test-" not in json.dumps(server)


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
@pytest.mark.parametrize(
    "invalid, message",
    [
        ({"name": "another-package"}, "name or version"),
        ({"version": "1.0.0"}, "name or version"),
        ({"text": "missing"}, "ownership marker"),
        ({"text": MARKER.replace(NAME, NAME + "-other")}, "ownership marker"),
    ],
)
def test_rejects_wrong_distribution(project, kind, invalid, message):
    for artifact in ("wheel", "sdist"):
        distribution(project, artifact, **(invalid if kind == artifact else {}))
    with pytest.raises(ValueError, match=message):
        build_manifest(project)


def test_missing_or_stale_distributions(project):
    with pytest.raises(ValueError, match="found 0"):
        build_manifest(project)
    distribution(project, "wheel")
    distribution(project, "sdist")
    (project / "dist" / "old.whl").touch()
    with pytest.raises(ValueError, match="found 2"):
        build_manifest(project)
