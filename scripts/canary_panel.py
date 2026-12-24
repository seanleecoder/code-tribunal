#!/usr/bin/env python3
"""The panel campaign's steps: wait for one real review run, then validate its artifacts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai_review.canary_repo_read import (
    UNREAD_REASONS,
    WITNESSED_REVIEWERS,
    read_witness,
    witness_path,
)
from ai_review.reviewers import ACTIVE_REVIEWERS
from ai_review.schema import batch_usable, load_json_file, validate_artifact
from candidate_canary_common import Step, StepFailure, expect


def _load(path: Path, schema: str | None = None) -> dict[str, Any]:
    try:
        value = load_json_file(path)
        if not isinstance(value, dict):
            raise ValueError("not a JSON object")
        if schema is not None:
            validate_artifact(value, schema)
    except OSError, ValueError:
        # The cause can quote model output, and step errors are published.
        raise StepFailure(f"{path.parent.name}/{path.name} is missing or invalid") from None
    return value


def validate_panel(platform: str, collected: Path, reviewer_image: str) -> dict[str, Any]:
    """Check every seat, the consensus, and the post; return the redacted observation."""
    output = collected / "out"
    manifest = _load(collected / "inputs" / "manifest.json")
    seats: dict[str, dict[str, Any]] = {}
    for reviewer in ACTIVE_REVIEWERS:
        finding_batch = _load(output / "findings" / f"{reviewer}.json", "finding_batch.schema.json")
        critique_batch = _load(
            output / "critiques" / f"{reviewer}.json", "critique_batch.schema.json"
        )
        expect(
            finding_batch["reviewer"] == reviewer and critique_batch["critic"] == reviewer,
            f"{reviewer} outcome filename identity mismatch",
        )
        expect(batch_usable(finding_batch), f"{reviewer} finding batch is not resolution-eligible")
        expect(
            critique_batch.get("adapter_status") == "success",
            f"{reviewer} critique batch did not record success",
        )
        for artifact in (finding_batch, critique_batch):
            expect(
                artifact.get("run_id") == manifest["run_id"]
                and artifact.get("effective_config_sha256") == manifest["effective_config_sha256"],
                f"{reviewer} artifact run identity does not match",
            )
        # A seat whose output carries no tool telemetry has nothing to witness (SPEC-69).
        repository_read: bool | str = "unverified"
        if reviewer in WITNESSED_REVIEWERS:
            witness = _load(output / witness_path(reviewer))
            expected = read_witness(platform, reviewer, reviewer_image, manifest, observed=True)
            # Step errors are published, so quote only the runner's own fixed text.
            reason = witness.get("reason")
            detail = f": {reason}" if reason in UNREAD_REASONS else ""
            # Equality alone would accept `observed: 1`, since 1 == True.
            expect(
                witness == expected and witness["observed"] is True,
                f"{reviewer} repository read was not verified{detail}",
            )
            repository_read = True
        seats[reviewer] = {
            "review": {
                "status": finding_batch["adapter_status"],
                "model": finding_batch.get("model"),
                "repository_read": repository_read,
            },
            "critique": {"status": critique_batch["adapter_status"]},
        }

    consensus = _load(output / "consensus" / "consensus.json", "consensus.schema.json")
    expect(consensus.get("panel_status") == "full", "panel_status is not full")
    for field in ("successful_reviewers", "resolution_eligible_reviewers"):
        expect(set(consensus.get(field, [])) == set(ACTIVE_REVIEWERS), f"{field} is incomplete")
    post = _load(output / "post" / "post_result.json", "post_result.schema.json")
    expect(post.get("status") == "success", "posting did not succeed")
    expect(bool(post.get("posted_discussions")), "posted no finding thread")
    return {
        "run_id": manifest["run_id"],
        "seats": seats,
        "panel_status": consensus["panel_status"],
        "posted_thread_count": len(post["posted_discussions"]),
    }


def panel_steps(
    platform: str,
    state: dict[str, Any],
    workdir: Path,
    collect: Callable[[Path], dict[str, Any]],
) -> tuple[tuple[str, Step], ...]:
    """``collect`` waits for the run, fills ``inputs/`` and ``out/``, and names the run."""
    collected = workdir / "result"
    reviewer_image = state["candidate"]["reviewer_image"]
    return (
        ("review_run", lambda: collect(collected)),
        ("panel", lambda: validate_panel(platform, collected, reviewer_image)),
    )
