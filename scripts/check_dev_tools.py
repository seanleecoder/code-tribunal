#!/usr/bin/env python3
"""Check that Ruff and mypy run at the versions pinned in requirements-dev.txt."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from check_supply_chain_pins import (
    DEV_REQUIREMENTS,
    EXACT_REQUIREMENT,
    requirement_lines,
    without_marker,
)

TOOLS = ("ruff", "mypy")


def required_versions(path: Path = DEV_REQUIREMENTS) -> dict[str, str]:
    pins = [without_marker(line) for line in requirement_lines(path.read_text())]
    pairs = [pin.split("==", 1) for pin in pins if EXACT_REQUIREMENT.fullmatch(pin)]
    versions = {name: version for name, version in pairs if name in TOOLS}
    if sorted(name for name, _ in pairs if name in TOOLS) != sorted(TOOLS):
        raise ValueError(f"{path} must pin each of {', '.join(TOOLS)} exactly once")
    return versions


def check_tool(name: str, expected: str) -> bool:
    """Ask the tool itself: wheel metadata can disagree with the binary that runs."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", name, "--version"],
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"BLOCKED: {name} unavailable: {error}", file=sys.stderr)
        return False
    if result.returncode == 0 and result.stdout.split()[:2] == [name, expected]:
        return True
    print(
        f"BLOCKED: {name} must execute pinned version {expected}; "
        f"{sys.executable} ran: {(result.stdout + result.stderr).strip()}",
        file=sys.stderr,
    )
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", nargs="+", choices=TOOLS)
    args = parser.parse_args(argv)
    try:
        versions = required_versions()
    except (OSError, ValueError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    return 0 if all([check_tool(name, versions[name]) for name in args.tools]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
