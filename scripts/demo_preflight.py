#!/usr/bin/env python3
"""Read-only preflight of the demo consumers before a live evidence campaign.

Checks the drift that surfaced mid-campaign during 2.0.0. It fails on a
required status check nothing reports any more, a sticky mock variable, an
unsupported GitLab variable that fails config load, ``AI_REVIEW_MANUAL=true`` on
either consumer, a roster that names a paused seat, and a missing credential. The
GitLab credentials that a campaign needs, the manual flag and the roster are read at
``environment_scope="*"``. Every stored GitLab credential, including a paused seat's,
must be protected and masked at every scope; a paused seat's may be absent. It warns
about unsupported GitHub variables and when the resolve token is more than 60 days
old. It changes nothing. It needs an authenticated ``gh`` and ``glab``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ai_review.canary_repo_read import CANARY_REVIEW_ENV
from ai_review.config import unknown_environment_overrides
from ai_review.reviewers import PAUSED_REVIEWERS
from candidate_canary_common import (
    DEMO_PROJECT,
    DEMO_REPOSITORY,
    GITHUB_SECRETS,
    GITLAB_ISOLATION_SECRETS,
    GITLAB_SECRETS,
)

MOCK_VARIABLES = frozenset(
    {
        "AI_REVIEW_LOCAL_MOCK",
        "AI_REVIEW_ALLOW_LOCAL_MOCK",
        "AI_REVIEW_MOCK_SCENARIO",
    }
)
# The resolve token is a fine-grained GitHub token, which expires, and an expired
# one prevents thread mutations, so its age is surfaced before a run.
EXPIRING_SECRET = "AI_REVIEW_GITHUB_RESOLVE_TOKEN"
SECRET_AGE_WARNING_DAYS = 60

Runner = Callable[..., str]


class PreflightError(RuntimeError):
    pass


@dataclass(frozen=True)
class Check:
    level: str  # "FAIL" or "WARN"
    message: str


def _cli(*args: str) -> str:
    completed = subprocess.run(list(args), text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "command failed"
        raise PreflightError(f"{' '.join(args[:3])} failed: {detail}")
    return completed.stdout


def _json(runner: Runner, *args: str) -> Any:
    return json.loads(runner(*args) or "null")


def _github_inventory(runner: Runner, path: str, key: str | None = None) -> list[dict[str, Any]]:
    pages = (
        _json(runner, "gh", "api", path, "--hostname", "github.com", "--paginate", "--slurp") or []
    )
    return [item for page in pages for item in (page[key] if key else page)]


def _age_days(timestamp: str, now: datetime) -> int:
    return (now - datetime.fromisoformat(timestamp.replace("Z", "+00:00"))).days


def _variable_checks(platform: str, names: set[str]) -> list[Check]:
    # GitHub exports a fixed set of known vars into prepare; GitLab project
    # variables become environment variables and can fail configuration loading.
    level, consequence = (
        ("WARN", "it is not passed to prepare; delete it")
        if platform == "github"
        else ("FAIL", "it fails config load")
    )
    return (
        [
            Check("FAIL", f"{platform}: mock variable {name} is set; delete it before a run")
            for name in sorted(names & MOCK_VARIABLES)
        ]
        + [
            Check("FAIL", f"{platform}: canary-only variable {name} is set on the demo project")
            for name in sorted(names & CANARY_REVIEW_ENV)
        ]
        + [
            Check(level, f"{platform}: unsupported variable {name} is set; {consequence}")
            for name in unknown_environment_overrides(names)
        ]
    )


def github_checks(runner: Runner, now: datetime) -> list[Check]:
    repo = f"repos/{DEMO_REPOSITORY}"
    checks: list[Check] = []

    try:
        protection = _json(
            runner, "gh", "api", f"{repo}/branches/main/protection", "--hostname", "github.com"
        )
    except PreflightError as exc:
        if "Branch not protected" not in str(exc):
            raise
        protection = {}
    required = protection.get("required_status_checks") or {}
    contexts = required.get("contexts") or []
    if contexts:
        checks.append(Check("FAIL", f"github: main requires status checks {contexts}; none report"))
    rulesets = _github_inventory(runner, f"{repo}/rulesets")
    for ruleset in rulesets:
        if ruleset.get("enforcement") == "active":
            checks.append(
                Check(
                    "WARN",
                    f"github: active ruleset {ruleset.get('name')!r}; confirm it "
                    "requires no status check",
                )
            )

    variables = {
        item["name"]: item["value"]
        for item in _github_inventory(runner, f"{repo}/actions/variables", "variables")
    }
    checks.extend(_variable_checks("github", set(variables)))
    # GitHub Actions compares strings case-insensitively in workflow conditions.
    if variables.get("AI_REVIEW_MANUAL", "").lower() == "true":
        checks.append(
            Check(
                "FAIL",
                "github: AI_REVIEW_MANUAL=true skips the automatic pull-request "
                "runs the Chain B procedure re-runs",
            )
        )
    checks.extend(_paused_seat_checks("github", variables.get("AI_REVIEW_REVIEWERS", "")))

    secrets = {
        item["name"]: item["updated_at"]
        for item in _github_inventory(runner, f"{repo}/actions/secrets", "secrets")
    }
    checks.extend(
        Check("FAIL", f"github: secret {name} is missing")
        for name in GITHUB_SECRETS
        if name not in secrets
    )
    if (
        EXPIRING_SECRET in secrets
        and (age := _age_days(secrets[EXPIRING_SECRET], now)) > SECRET_AGE_WARNING_DAYS
    ):
        checks.append(
            Check(
                "WARN",
                f"github: secret {EXPIRING_SECRET} last set {age} days ago; "
                "confirm the token has not expired",
            )
        )
    return checks


def _paused_seat_checks(platform: str, roster: str) -> list[Check]:
    paused = sorted(PAUSED_REVIEWERS & {name.strip() for name in roster.split(",")})
    if not paused:
        return []
    return [Check("FAIL", f"{platform}: AI_REVIEW_REVIEWERS names paused reviewers {paused}")]


def gitlab_checks(runner: Runner) -> list[Check]:
    variables = (
        _json(
            runner,
            "glab",
            "api",
            f"projects/{DEMO_PROJECT}/variables?per_page=100",
            "--hostname",
            "gitlab.com",
            "--paginate",
            "--output",
            "json",
        )
        or []
    )
    # Review jobs declare no environment, so only wildcard entries are available.
    by_name = {item["key"]: item for item in variables if item.get("environment_scope") == "*"}
    checks = _variable_checks("gitlab", {item["key"] for item in variables})
    if by_name.get("AI_REVIEW_MANUAL", {}).get("value") == "true":
        checks.append(
            Check(
                "FAIL",
                "gitlab: AI_REVIEW_MANUAL=true makes prepare_ai_review manual; "
                "automatic campaigns require it to start without manual intervention",
            )
        )
    roster = str(by_name.get("AI_REVIEW_REVIEWERS", {}).get("value", ""))
    checks.extend(_paused_seat_checks("gitlab", roster))
    for name in GITLAB_ISOLATION_SECRETS:
        if name in GITLAB_SECRETS and name not in by_name:
            checks.append(
                Check("FAIL", f"gitlab: variable {name} is missing for environment_scope='*'")
            )
        # A job on any branch can name an environment, so every scope must be safe.
        checks.extend(
            Check(
                "FAIL",
                f"gitlab: variable {name} must be protected and masked "
                f"for environment_scope={item.get('environment_scope')!r}",
            )
            for item in variables
            if item["key"] == name and not (item.get("protected") and item.get("masked"))
        )
    return checks


def run(runner: Runner = _cli, now: datetime | None = None) -> list[Check]:
    return github_checks(runner, now or datetime.now(UTC)) + gitlab_checks(runner)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        checks = run()
    except PreflightError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for check in checks:
        print(f"{check.level}: {check.message}")
    if not checks:
        print("OK: both demo consumers are ready for a live campaign")
    return 1 if any(check.level == "FAIL" for check in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
