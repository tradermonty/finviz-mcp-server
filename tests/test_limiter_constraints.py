"""Keep both install paths compatible with sec-edgar-api 1.1."""

import tomllib
from pathlib import Path

from packaging.requirements import Requirement


def test_edgar_limiter_constraints():
    root = Path(__file__).resolve().parents[1]
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for entries in (metadata["project"]["dependencies"], requirements):
        limiter = next(
            Requirement(s) for s in entries if s.startswith("pyrate-limiter")
        )
        assert "3.1.0" in limiter.specifier
        assert "4.0.0" not in limiter.specifier
        assert "4.6.0" not in limiter.specifier
