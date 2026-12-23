#!/usr/bin/env python3
"""Validate a real-provider candidate canary and emit private redacted metadata."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ai_review.canary_repo_read import WITNESSED_REVIEWERS, read_witness, witness_path
from ai_review.reviewers import ACTIVE_REVIEWERS
from ai_review.schema import (
    batch_usable,
    load_json_file,
    validate_artifact,
    write_canonical_json,
)
from candidate_canary_common import read_state

CLEANUP_STATUSES = ("success", "failure", "cancelled", "skipped")


class CanaryValidationError(RuntimeError):
    pass


def _load(path: Path, schema: str) -> dict[str, Any]:
    value = load_json_file(path)
    validate_artifact(value, schema)
    return value


def _summary_base(
    *,
    platform: str,
    runtime_source: str,
    base_image: str,
    reviewer_image: str,
    external_run_url: str,
    change_url: str,
) -> dict[str, Any]:
    return {
        "schema_version": "candidate_canary_summary.v1",
        "platform": platform,
        "candidate": {
            "runtime_source": runtime_source,
            "base_image": base_image,
            "reviewer_image": reviewer_image,
        },
        "external_run_url": external_run_url,
        "change_url": change_url,
    }


def build_incomplete_summary(
    *,
    platform: str,
    runtime_source: str,
    base_image: str,
    reviewer_image: str,
    external_run_url: str,
    change_url: str,
    cleanup_status: str,
) -> dict[str, Any]:
    return {
        **_summary_base(
            platform=platform,
            runtime_source=runtime_source,
            base_image=base_image,
            reviewer_image=reviewer_image,
            external_run_url=external_run_url,
            change_url=change_url,
        ),
        "seats": {"status": "incomplete"},
        "consensus": {"status": "incomplete"},
        "posting": {"status": "incomplete"},
        "cleanup": cleanup_status,
    }


def validate_run(
    *,
    platform: str,
    inputs: Path,
    output: Path,
    runtime_source: str,
    base_image: str,
    reviewer_image: str,
    external_run_url: str,
    change_url: str,
    cleanup_status: str,
) -> dict[str, Any]:
    manifest = load_json_file(inputs / "manifest.json")
    seats: dict[str, dict[str, Any]] = {}
    for reviewer in ACTIVE_REVIEWERS:
        finding_batch = _load(output / "findings" / f"{reviewer}.json", "finding_batch.schema.json")
        critique_batch = _load(
            output / "critiques" / f"{reviewer}.json", "critique_batch.schema.json"
        )
        if finding_batch["reviewer"] != reviewer or critique_batch["critic"] != reviewer:
            raise CanaryValidationError(f"{platform} {reviewer} outcome filename identity mismatch")
        if not batch_usable(finding_batch):
            raise CanaryValidationError(
                f"{platform} {reviewer} finding batch is not resolution-eligible"
            )
        if critique_batch.get("adapter_status") != "success":
            raise CanaryValidationError(
                f"{platform} {reviewer} critique batch did not record success"
            )
        for artifact in (finding_batch, critique_batch):
            if (
                artifact.get("run_id") != manifest["run_id"]
                or artifact.get("effective_config_sha256") != manifest["effective_config_sha256"]
            ):
                raise CanaryValidationError(
                    f"{platform} {reviewer} artifact run identity does not match"
                )
        seats[reviewer] = {
            "review": {
                "status": finding_batch["adapter_status"],
                "model": finding_batch.get("model"),
            },
            "critique": {"status": critique_batch["adapter_status"]},
        }

    consensus = _load(output / "consensus" / "consensus.json", "consensus.schema.json")
    post = _load(output / "post" / "post_result.json", "post_result.schema.json")
    expected = set(ACTIVE_REVIEWERS)
    if consensus.get("panel_status") != "full":
        raise CanaryValidationError(f"{platform} panel_status is not full")
    if set(consensus.get("successful_reviewers", [])) != expected:
        raise CanaryValidationError(f"{platform} successful reviewer set is incomplete")
    if set(consensus.get("resolution_eligible_reviewers", [])) != expected:
        raise CanaryValidationError(f"{platform} resolution-eligible set is incomplete")
    if post.get("status") != "success":
        raise CanaryValidationError(f"{platform} posting did not succeed")
    if not post.get("posted_discussions"):
        raise CanaryValidationError(f"{platform} posted no finding thread")

    for reviewer in WITNESSED_REVIEWERS:
        try:
            witness = load_json_file(output / witness_path(reviewer))
        except OSError, ValueError:
            raise CanaryValidationError(
                f"{platform} {reviewer} repository read evidence is missing or invalid"
            ) from None
        expected_witness = read_witness(platform, reviewer, reviewer_image, manifest, observed=True)
        # Equality alone would accept `observed: 1`, since 1 == True.
        if witness != expected_witness or witness["observed"] is not True:
            raise CanaryValidationError(f"{platform} {reviewer} repository read was not verified")
        seats[reviewer]["review"]["repository_read"] = True
    # A seat whose output carries no tool telemetry has nothing to witness (SPEC-69).
    for reviewer in set(ACTIVE_REVIEWERS) - set(WITNESSED_REVIEWERS):
        seats[reviewer]["review"]["repository_read"] = "unverified"

    return {
        **_summary_base(
            platform=platform,
            runtime_source=runtime_source,
            base_image=base_image,
            reviewer_image=reviewer_image,
            external_run_url=external_run_url,
            change_url=change_url,
        ),
        "run_id": manifest["run_id"],
        "seats": seats,
        "consensus": {
            "panel_status": consensus["panel_status"],
            "successful_reviewers": consensus["successful_reviewers"],
            "resolution_eligible_reviewers": consensus["resolution_eligible_reviewers"],
        },
        "posting": {
            "status": post["status"],
            "posted_thread_count": len(post["posted_discussions"]),
        },
        "cleanup": cleanup_status,
    }


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", choices=("github", "gitlab"), required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--runtime-source", required=True)
    parser.add_argument("--base-image", required=True)
    parser.add_argument("--reviewer-image", required=True)
    parser.add_argument("--cleanup-status", choices=CLEANUP_STATUSES, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    parser.add_argument("--incomplete", action="store_true")
    args = parser.parse_args(argv)
    state = read_state(args.state) if args.state.exists() else {}
    summary_args = {
        "platform": args.platform,
        "runtime_source": args.runtime_source,
        "base_image": args.base_image,
        "reviewer_image": args.reviewer_image,
        "external_run_url": str(state.get("external_run_url") or "unavailable"),
        "change_url": str(state.get("change_url") or "unavailable"),
        "cleanup_status": args.cleanup_status,
    }
    if args.incomplete:
        summary = build_incomplete_summary(**summary_args)
    else:
        if args.inputs is None or args.output is None:
            parser.error("--inputs and --output are required unless --incomplete is set")
        summary = validate_run(inputs=args.inputs, output=args.output, **summary_args)
    write_canonical_json(args.summary_out, summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
