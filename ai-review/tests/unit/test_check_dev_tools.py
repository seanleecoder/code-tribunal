from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.repository_script import load_repository_script

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check_dev_tools.py"
tools = load_repository_script("check_dev_tools", SCRIPT)


def test_versions_come_from_existing_exact_pins(tmp_path: Path) -> None:
    path = tmp_path / "requirements-dev.txt"
    path.write_text('ruff==0.17.1; sys_platform != "android"\nmypy==2.4.0\npytest==9.1.1\n')
    assert tools.required_versions(path) == {"ruff": "0.17.1", "mypy": "2.4.0"}


@pytest.mark.parametrize(
    "pins", ["ruff==0.17.1\nruff==0.17.2", "ruff>=0.17.1", "ruff==0.17.1,<1", ""]
)
def test_duplicate_loose_and_missing_pins_are_rejected(tmp_path: Path, pins: str) -> None:
    path = tmp_path / "requirements-dev.txt"
    path.write_text(f"{pins}\nmypy==2.4.0\n")
    with pytest.raises(ValueError, match="exactly once"):
        tools.required_versions(path)


@pytest.mark.parametrize(
    "stdout,exit_code,accepted",
    [
        ("mypy 2.4.0 (compiled: yes)\n", 0, True),
        ("mypy 2.3.0\n", 0, False),
        ("mypy 2.4.0\n", 1, False),
        ("", 0, False),
    ],
)
def test_executed_version_controls_gate(
    monkeypatch, capsys, stdout: str, exit_code: int, accepted: bool
) -> None:
    def run(command, **_kwargs):
        assert command == [sys.executable, "-m", "mypy", "--version"]
        return subprocess.CompletedProcess(command, exit_code, stdout, "tool diagnostics")

    monkeypatch.setattr(tools.subprocess, "run", run)
    assert tools.check_tool("mypy", "2.4.0") is accepted
    assert ("BLOCKED: mypy" in capsys.readouterr().err) is not accepted


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired(["ruff"], 20), OSError("missing")])
def test_hung_or_unavailable_tool_is_not_accepted(monkeypatch, error: Exception) -> None:
    def run(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(tools.subprocess, "run", run)
    assert not tools.check_tool("ruff", "0.17.1")
