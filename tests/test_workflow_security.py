"""Workflow pinning and dependency-update policy checks."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def test_all_external_actions_are_pinned_to_full_commit_shas():
    uses_pattern = re.compile(
        r"uses:\s+([^/\s]+/[^@\s]+)@([0-9a-f]{40})(?:\s+#\s+(\S+))?$"
    )
    for path in WORKFLOWS:
        for line_number, line in enumerate(path.read_text().splitlines(), 1):
            stripped = line.strip()
            if not stripped.startswith("- uses:") and not stripped.startswith("uses:"):
                continue
            match = uses_pattern.search(stripped)
            assert (
                match
            ), f"{path.name}:{line_number} is not pinned to a full SHA: {line}"
            assert match.group(
                3
            ), f"{path.name}:{line_number} is missing a version comment"


def test_workflows_parse_as_yaml():
    for path in WORKFLOWS:
        data = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        assert isinstance(data, dict), path.name
        assert "jobs" in data, path.name


def test_dependabot_groups_actions_and_python_manifests():
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    updates = config["updates"]
    ecosystems = {(item["package-ecosystem"], item["directory"]) for item in updates}
    assert ("github-actions", "/") in ecosystems
    assert ("pip", "/") in ecosystems
    assert ("pip", "/deploy/cloud") in ecosystems
    assert ("pip", "/scripts") in ecosystems
    for item in updates:
        assert item["schedule"]["interval"] == "weekly"
        assert item["groups"], f"missing group for {item}"
