#!/usr/bin/env python3
"""Validate private candidate-canary source, image, and attestation identity."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

from release_common import (
    DIGEST_RE,
    FULL_SHA_RE,
    IMAGE_NAME_RE,
    IMAGE_WORKFLOW,
    REPOSITORY,
    canonical_json_bytes,
    git_is_ancestor,
    image_ref,
)

SOURCE_REF = "refs/heads/main"
SIGNER_IDENTITY = f"https://github.com/{REPOSITORY}/{IMAGE_WORKFLOW}@{SOURCE_REF}"
# Campaign -> the platforms it runs on. Each pair is one job of candidate-canary.yml,
# which uploads one summary artifact.
CAMPAIGNS = {
    "panel": ("github", "gitlab"),
    "lifecycle": ("github", "gitlab"),
    "hostile": ("gitlab",),
}
CANDIDATE_SCHEMA = "candidate_canary_identity.v1"
SUMMARY_SCHEMA = "candidate_canary_summary.v2"
EXPECTED_IMAGE_NAMES = {
    role: f"ghcr.io/{REPOSITORY}/ai-review-{role}" for role in ("base", "reviewer")
}


class CandidateIdentityError(RuntimeError):
    pass


def _run(*args: str) -> str:
    completed = subprocess.run(list(args), check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "command failed"
        raise CandidateIdentityError(f"{' '.join(args[:2])} failed: {detail}")
    return completed.stdout.strip()


def _coordinates(value: str, *, role: str, runtime_source: str) -> dict[str, str]:
    try:
        tagged_name, digest = value.rsplit("@", 1)
        name, _tag = tagged_name.rsplit(":", 1)
    except ValueError as exc:
        raise CandidateIdentityError(
            f"{role} image is not a digest-pinned image reference"
        ) from exc
    if IMAGE_NAME_RE.fullmatch(name) is None or name != EXPECTED_IMAGE_NAMES[role]:
        raise CandidateIdentityError(f"{role} image name is not the approved subject")
    if DIGEST_RE.fullmatch(digest) is None:
        raise CandidateIdentityError(f"{role} image digest is invalid")
    coordinates = {"name": name, "digest": digest}
    if image_ref(coordinates, runtime_source) != value:
        raise CandidateIdentityError(f"{role} image tag does not match candidate runtime source")
    return coordinates


def validate_inputs(
    runtime_source: str, base_image: str, reviewer_image: str
) -> dict[str, dict[str, str]]:
    if FULL_SHA_RE.fullmatch(runtime_source) is None:
        raise CandidateIdentityError("runtime_source must be a full lowercase commit")
    if not git_is_ancestor(runtime_source, "origin/main"):
        raise CandidateIdentityError("runtime_source is not reachable from protected main")
    return {
        "base": _coordinates(base_image, role="base", runtime_source=runtime_source),
        "reviewer": _coordinates(reviewer_image, role="reviewer", runtime_source=runtime_source),
    }


def campaign_selection(value: str) -> list[str]:
    selected = value.split(",")
    if any(campaign not in CAMPAIGNS for campaign in selected):
        raise CandidateIdentityError(
            f"campaigns must be a comma-separated subset of {tuple(CAMPAIGNS)}"
        )
    if len(set(selected)) != len(selected):
        raise CandidateIdentityError("campaigns must not repeat")
    return selected


def job_matrix(campaigns: list[str]) -> list[dict[str, str]]:
    return [
        {"campaign": campaign, "platform": platform}
        for campaign in campaigns
        for platform in CAMPAIGNS[campaign]
    ]


def verify_pulled_image(*, role: str, image: str, runtime_source: str) -> None:
    coordinates = _coordinates(image, role=role, runtime_source=runtime_source)
    revision = _run(
        "docker",
        "inspect",
        "--format",
        '{{ index .Config.Labels "org.opencontainers.image.revision" }}',
        image,
    )
    if revision != runtime_source:
        raise CandidateIdentityError(f"{role} image revision label does not match")
    repo_digests = _run(
        "docker",
        "inspect",
        "--format",
        "{{range .RepoDigests}}{{println .}}{{end}}",
        image,
    ).splitlines()
    expected_digest = f"{coordinates['name']}@{coordinates['digest']}"
    if expected_digest not in repo_digests:
        raise CandidateIdentityError(
            f"{role} image local RepoDigests do not contain {expected_digest}"
        )
    # gh enforces these identities against the signed certificate. Searching the
    # statement's metadata for R would not establish source or signer identity.
    _run(
        "gh",
        "attestation",
        "verify",
        f"oci://{image}",
        "--repo",
        REPOSITORY,
        "--predicate-type",
        "https://slsa.dev/provenance/v1",
        "--source-ref",
        SOURCE_REF,
        "--source-digest",
        runtime_source,
        "--cert-identity",
        SIGNER_IDENTITY,
    )


def _branch_name() -> str:
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    if not run_id.isdigit() or not attempt.isdigit():
        raise CandidateIdentityError("GITHUB_RUN_ID and GITHUB_RUN_ATTEMPT must be numeric")
    return f"candidate-canary-{run_id}-{attempt}"


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-source", required=True)
    parser.add_argument("--base-image", required=True)
    parser.add_argument("--reviewer-image", required=True)
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--campaigns", required=True)
    parser.add_argument("--verify-images", action="store_true")
    # The identity the release check reads back; written only once images verify.
    parser.add_argument("--candidate-out", type=Path)
    args = parser.parse_args(argv)
    if args.candidate_out is not None and not args.verify_images:
        parser.error("--candidate-out requires --verify-images")
    campaigns = campaign_selection(args.campaigns)
    validate_inputs(args.runtime_source, args.base_image, args.reviewer_image)
    if args.github_output is not None:
        with args.github_output.open("a", encoding="utf-8") as output:
            output.write(f"branch={_branch_name()}\n")
            output.write(f"matrix={json.dumps(job_matrix(campaigns))}\n")
    if args.verify_images:
        for role, image in (("base", args.base_image), ("reviewer", args.reviewer_image)):
            verify_pulled_image(role=role, image=image, runtime_source=args.runtime_source)
    if args.candidate_out is not None:
        args.candidate_out.parent.mkdir(parents=True, exist_ok=True)
        args.candidate_out.write_bytes(
            canonical_json_bytes(
                {
                    "schema_version": CANDIDATE_SCHEMA,
                    "runtime_source": args.runtime_source,
                    "base_image": args.base_image,
                    "reviewer_image": args.reviewer_image,
                    "campaigns": campaigns,
                }
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
