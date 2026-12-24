"""The packaged-image checks, run here against the checkout and against broken trees."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from tests.support.repository_script import load_repository_script

ROOT = Path(__file__).resolve().parents[3]
INSTALL = ROOT / "ai-review"
harness = load_repository_script("smoke_harness", ROOT / "scripts/smoke_harness.py")
smoke = load_repository_script("smoke_packaged", ROOT / "scripts/smoke_packaged.py")


@pytest.fixture(autouse=True)
def checkout(monkeypatch) -> None:
    monkeypatch.setenv("PYTHONPATH", str(INSTALL / "src"))
    monkeypatch.setattr(smoke, "FIXTURES", INSTALL / "tests/fixtures")


def test_the_checkout_passes_every_check_that_needs_no_image(tmp_path: Path) -> None:
    base = smoke.base(INSTALL, tmp_path)
    assert [label for label, _run in base] == [
        "imports",
        "start-input_bundle",
        "start-consensus",
        "start-post",
        "start-schema",
        "resources",
    ]
    pipeline = smoke.mock_pipeline(INSTALL, tmp_path)
    seats = ("claude", "codex", "opencode")
    assert [label for label, _run in pipeline] == [
        "prepare",
        *(f"review-{seat}" for seat in seats),
        *(f"critique-{seat}" for seat in seats),
        "consensus",
    ]
    assert harness.run_cases("PACKAGED", [*base, *pipeline]) == 0


def test_the_reviewer_profile_adds_what_only_that_image_ships(tmp_path: Path) -> None:
    labels = [label for label, _run in smoke.reviewer(INSTALL, tmp_path)]
    assert labels[:4] == ["licences", "claude-package", "no-bubblewrap", "prepare"]


def test_a_stage_that_exits_nonzero_or_writes_nothing_fails(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="exit 3: broken"):
        smoke._run([sys.executable, "-c", "print('broken'); raise SystemExit(3)"], tmp_path)
    cases = dict(smoke.mock_pipeline(INSTALL, tmp_path))
    # No prepared inputs: the seat must not pass on an earlier or absent artifact.
    with pytest.raises(AssertionError, match="exit "):
        cases["review-claude"]()


@pytest.mark.parametrize("damage", ["rules", "adapter", "schema"])
def test_missing_or_broken_resources_fail(tmp_path: Path, monkeypatch, damage: str) -> None:
    from ai_review import reviewers, schema

    for name in ("adapters", "config", "rules", "schemas"):
        shutil.copytree(INSTALL / name, tmp_path / name)
    monkeypatch.setattr(schema, "schema_dir", lambda: tmp_path / "schemas")
    monkeypatch.setattr(reviewers, "trusted_runtime_root", lambda: tmp_path)
    smoke.check_resources(tmp_path)
    if damage == "rules":
        (tmp_path / "rules/README.md").unlink()
    elif damage == "adapter":
        (tmp_path / "adapters/codex.sh").chmod(0o644)
    else:
        (tmp_path / "schemas/state.schema.json").write_text('{"type": 1}')
    with pytest.raises(Exception, match="rules|codex.sh is not executable|not valid"):
        smoke.check_resources(tmp_path)


def test_licence_and_package_checks_reject_a_changed_cli_layer(tmp_path: Path, monkeypatch) -> None:
    licences = tmp_path / "licenses"
    shutil.copytree(INSTALL / "images/licenses", licences)
    smoke.check_licences(tmp_path)
    shutil.rmtree(licences / "ripgrep")
    with pytest.raises(AssertionError, match="ripgrep"):
        smoke.check_licences(tmp_path)

    monkeypatch.setattr(smoke, "NODE_MODULES", tmp_path)
    claude = tmp_path / "@anthropic-ai"
    for name, binary in (("claude-code", "bin/claude.exe"), ("claude-code-linux-x64", "claude")):
        (claude / name / binary).parent.mkdir(parents=True)
        (claude / name / "LICENSE.md").write_text("licence")
    linked = claude / "claude-code/bin/claude.exe"
    linked.write_text("binary")
    os.symlink(linked, claude / "claude-code-linux-x64/claude")
    smoke.check_claude_package()
    (claude / "claude-code-linux-x64/claude").unlink()
    (claude / "claude-code-linux-x64/claude").write_text("binary")
    with pytest.raises(AssertionError, match="twice"):
        smoke.check_claude_package()

    with pytest.raises(AssertionError, match="did not ship"):
        smoke.check_no_bubblewrap()
    (tmp_path / "@openai/codex").mkdir(parents=True)
    smoke.check_no_bubblewrap()
    (tmp_path / "@openai/codex/bwrap").touch()
    with pytest.raises(AssertionError, match="bubblewrap ships"):
        smoke.check_no_bubblewrap()
