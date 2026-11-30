from __future__ import annotations

import re
from pathlib import Path

import smc_engine

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None


def project_version(pyproject: Path) -> str:
    if tomllib is not None:
        with pyproject.open("rb") as fh:
            return tomllib.load(fh)["project"]["version"]
    for line in pyproject.read_text(encoding="utf-8").splitlines():
        match = re.match(r'^version\s*=\s*["\']([^"\']+)["\']', line)
        if match:
            return match.group(1)
    raise AssertionError(f"no project version found in {pyproject}")


def test_version_matches_pyproject() -> None:
    root = Path(__file__).resolve().parents[1]
    assert smc_engine.__version__ == project_version(root / "pyproject.toml")
