"""Exercise the release gates and shell steps without contacting a registry."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/publish.yml"
# BaseLoader preserves the Actions "on" key and expression text as strings.
RELEASE = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
JOBS = RELEASE["jobs"]
REGISTRY = JOBS["registry"]


def test_manual_release_gates_and_permissions():
    assert set(RELEASE["on"]) == {"workflow_dispatch"}
    publish = RELEASE["on"]["workflow_dispatch"]["inputs"]["publish"]
    assert publish["type"] == "boolean" and publish["default"] == "false"
    assert RELEASE["permissions"] == {"contents": "read"}
    assert JOBS["publish"]["environment"]["name"] == "pypi"
    assert JOBS["publish"]["if"] == "github.ref == 'refs/heads/main' && inputs.publish"
    assert JOBS["publish"]["needs"] == "build"
    assert set(REGISTRY["needs"]) == {"build", "publish"}
    assert REGISTRY["if"] == (
        "github.repository == 'tradermonty/finviz-mcp-server' && "
        "github.ref == 'refs/heads/main' && inputs.publish && "
        "needs.publish.result == 'success'"
    )
    assert REGISTRY["permissions"] == {"id-token": "write"}
    assert "secrets." not in WORKFLOW.read_text()
    assert not any("checkout@" in step.get("uses", "") for step in REGISTRY["steps"])


def test_build_only_validates_and_separates_release_artifacts():
    steps = JOBS["build"]["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "build_registry_manifest.py" in commands
    assert "validate build/mcp/server.json" in commands
    assert " login " not in commands and " publish " not in commands
    uploads = {
        step["with"]["name"]: step["with"]["path"]
        for step in steps
        if step.get("uses", "").startswith("actions/upload-artifact@")
    }
    assert uploads == {
        "mcp-registry": "build/mcp/server.json",
        "distributions": "dist/",
    }
    assert REGISTRY["steps"][0]["with"] == {"name": "mcp-registry"}
    assert JOBS["publish"]["steps"][0]["with"]["name"] == "distributions"


def run_step(tmp_path, step, **env):
    return subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={"RUNNER_TEMP": str(tmp_path), "PATH": os.defpath, **env},
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Release runs on Ubuntu")
def test_manifest_integrity_check(tmp_path):
    step = next(s for s in REGISTRY["steps"] if "MANIFEST_SHA256" in s.get("env", {}))
    data = b'{"version":"1.0.1"}'
    manifest = tmp_path / "server.json"
    manifest.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    assert run_step(tmp_path, step, MANIFEST_SHA256=digest).returncode == 0
    manifest.write_bytes(b"{}")
    assert run_step(tmp_path, step, MANIFEST_SHA256=digest).returncode != 0


@pytest.mark.skipif(sys.platform != "linux", reason="Release runs on Ubuntu")
@pytest.mark.parametrize("failure", ["", "login", "publish"])
def test_publish_step_propagates_failures(tmp_path, failure):
    stub = tmp_path / "mcp-publisher"
    stub.write_text('#!/bin/sh\necho "$*" >> calls\n[ "$1" != "$FAIL" ]\n')
    stub.chmod(0o700)
    step = next(s for s in REGISTRY["steps"] if "login github-oidc" in s.get("run", ""))
    result = run_step(tmp_path, step, FAIL=failure)
    assert (result.returncode == 0) == (failure == "")
    expected = ["login github-oidc"]
    if failure != "login":
        expected.append("publish --skip-existing --retry-timeout=4m server.json")
    assert (tmp_path / "calls").read_text().splitlines() == expected
