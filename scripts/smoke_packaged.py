"""What only a built image can get wrong, run inside both images by ``smoke_image.sh``.

``base`` checks that the packaged runtime imports, starts and loads. ``reviewer``
checks what the CLI layer ships and drives every active seat through a mock review,
critique and consensus. The checkout suite owns behavior, and the CLI gates prove
that the real CLIs and adapter scripts run.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
import subprocess
import sys
from functools import partial
from pathlib import Path
from typing import Any

import smoke_harness
from smoke_harness import CASE_TIMEOUT_SECONDS, Cases

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NODE_MODULES = Path("/usr/local/lib/node_modules")
# The stage commands that the platform templates run in the base image.
ENTRY_POINTS = ("input_bundle", "consensus", "post", "schema")


def _run(command: list[str], cwd: Path, **env: str) -> None:
    done = subprocess.run(
        command,
        env={**os.environ, **env},
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=CASE_TIMEOUT_SECONDS,
        check=False,
    )
    assert done.returncode == 0, f"exit {done.returncode}: {(done.stdout + done.stderr)[-2000:]}"


def check_imports() -> None:
    import ai_review  # noqa: PLC0415

    modules = [m.name for m in pkgutil.walk_packages(ai_review.__path__, prefix="ai_review.")]
    assert modules, "the runtime package is empty"
    for name in modules:
        importlib.import_module(name)


def check_entry_point(name: str, scratch: Path) -> None:
    _run([sys.executable, "-P", "-m", f"ai_review.{name}", "--help"], scratch)


def check_resources(install: Path) -> None:
    import jsonschema  # noqa: PLC0415
    from ai_review.config import load_config  # noqa: PLC0415
    from ai_review.reviewers import REVIEWERS, resolve_adapter_path  # noqa: PLC0415
    from ai_review.schema import load_schema, schema_dir  # noqa: PLC0415

    assert load_config(install / "config/review.yaml").reviewers
    schemas = [path.name for path in schema_dir().glob("*.json")]
    assert schemas, f"no schemas in {schema_dir()}"
    for name in schemas:
        jsonschema.Draft202012Validator.check_schema(load_schema(name))
    # Rendering treats a missing rules directory as no rules, so nothing else fails.
    assert (install / "rules/README.md").is_file(), "the review rules did not ship"
    scripts = [install / "adapters/run_reviewer.sh"]
    scripts += [resolve_adapter_path(d) for d in REVIEWERS.values() if d.adapter_path is not None]
    for script in scripts:
        assert os.access(script, os.X_OK), f"{script} is not executable"


def check_licences(install: Path) -> None:
    licences = install / "licenses"
    assert (licences / "THIRD_PARTY_NOTICES.md").is_file(), "the notices did not ship"
    for component in ("codex", "ripgrep", "opencode"):
        assert list((licences / component).glob("LICENSE*")), f"no licence text for {component}"


def check_claude_package() -> None:
    """Both packages as npm installs them, and one copy of the linked binary."""
    packages = NODE_MODULES / "@anthropic-ai"
    names = sorted(path.name for path in packages.iterdir())
    assert names == ["claude-code", "claude-code-linux-x64"], f"unexpected packages: {names}"
    for name in names:
        assert (packages / name / "LICENSE.md").read_text().strip(), f"{name} has no licence"
    assert os.path.samefile(
        packages / "claude-code/bin/claude.exe", packages / "claude-code-linux-x64/claude"
    ), "the image stores the Claude Code binary twice"


def check_no_bubblewrap() -> None:
    packages = NODE_MODULES / "@openai"
    assert packages.is_dir(), "the Codex packages did not ship"
    assert not list(packages.rglob("bwrap")), "Codex's bundled bubblewrap ships"


def _load(path: Path, schema: str) -> dict[str, Any]:
    from ai_review.schema import load_json_file, validate_artifact  # noqa: PLC0415

    artifact: dict[str, Any] = load_json_file(path)
    validate_artifact(artifact, schema)
    return artifact


def mock_pipeline(install: Path, scratch: Path) -> Cases:
    """Every active seat through the shipped launcher, whatever the default roster is."""
    from ai_review.reviewers import ACTIVE_REVIEWERS  # noqa: PLC0415

    seats = sorted(ACTIVE_REVIEWERS)
    inputs, out = scratch / "inputs", scratch / "out"
    run = partial(
        _run,
        cwd=scratch,
        PYTHON=sys.executable,
        AI_REVIEW_INPUT_DIR=str(inputs),
        AI_REVIEW_OUTPUT_DIR=str(out),
        AI_REVIEW_REVIEWERS=",".join(seats),
        AI_REVIEW_LOCAL_MOCK="1",
        AI_REVIEW_ALLOW_LOCAL_MOCK="true",
    )

    def module(name: str, *arguments: object) -> None:
        run([sys.executable, "-P", "-m", f"ai_review.{name}", *map(str, arguments)])

    def prepare() -> None:
        config, diff = install / "config/review.yaml", FIXTURES / "diffs/simple.diff"
        repo = FIXTURES / "repos/simple"
        module(
            "input_bundle",
            *("local", "--config", config, "--diff", diff, "--repo", repo, "--out", inputs),
        )

    def stage(seat: str, name: str, output: str, identity: str) -> None:
        run([str(install / "adapters/run_reviewer.sh"), seat, name])
        outcome = _load(
            out / output / f"{seat}.json",
            "finding_batch.schema.json" if name == "review" else "critique_batch.schema.json",
        )
        assert (outcome[identity], outcome["adapter_status"]) == (seat, "success"), outcome

    def consensus() -> None:
        target = out / "consensus/consensus.json"
        module(
            "consensus",
            *("--inputs", inputs, "--findings-dir", out / "findings"),
            *("--critiques-dir", out / "critiques", "--out", target),
        )
        result = _load(target, "consensus.schema.json")
        assert sorted(result["successful_reviewers"]) == seats, result["run_health"]

    return [
        ("prepare", prepare),
        *((f"review-{s}", partial(stage, s, "review", "findings", "reviewer")) for s in seats),
        *((f"critique-{s}", partial(stage, s, "critique", "critiques", "critic")) for s in seats),
        ("consensus", consensus),
    ]


def base(install: Path, scratch: Path) -> Cases:
    return [
        ("imports", check_imports),
        *((f"start-{name}", partial(check_entry_point, name, scratch)) for name in ENTRY_POINTS),
        ("resources", partial(check_resources, install)),
    ]


def reviewer(install: Path, scratch: Path) -> Cases:
    return [
        ("licences", partial(check_licences, install)),
        ("claude-package", check_claude_package),
        ("no-bubblewrap", check_no_bubblewrap),
        *mock_pipeline(install, scratch),
    ]


if __name__ == "__main__":
    raise SystemExit(smoke_harness.main("PACKAGED", {"base": base, "reviewer": reviewer}))
