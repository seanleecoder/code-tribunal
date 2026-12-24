#!/usr/bin/env python3
"""Create, run, or clean up one candidate-canary campaign on one demo platform.

``run`` writes a redacted step summary and exits 1 when a step fails. ``cleanup``
is a separate action so that it still runs when the job is cancelled.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import canary_github
import canary_gitlab
from candidate_canary_common import Steps, read_state, run_steps

TIMEOUT_SECONDS = 7200
REQUIRED_OPTIONS = {
    "create": ("branch", "runtime_source", "base_image", "reviewer_image"),
    "run": ("summary_out",),
    "cleanup": (),
}


@dataclass(frozen=True)
class Campaign:
    create: Callable[[argparse.Namespace], object]
    steps: Callable[[dict[str, Any], Path, float], Steps]
    cleanup: Callable[[dict[str, Any]], None]


CAMPAIGNS = {
    ("github", "panel"): Campaign(
        canary_github.create_panel, canary_github.panel, canary_github.cleanup
    ),
    ("github", "lifecycle"): Campaign(
        canary_github.create_lifecycle, canary_github.lifecycle, canary_github.cleanup
    ),
    ("gitlab", "panel"): Campaign(
        canary_gitlab.create_panel, canary_gitlab.panel, canary_gitlab.cleanup
    ),
    ("gitlab", "lifecycle"): Campaign(
        canary_gitlab.create_lifecycle, canary_gitlab.lifecycle, canary_gitlab.cleanup_lifecycle
    ),
    ("gitlab", "hostile"): Campaign(
        canary_gitlab.create_hostile, canary_gitlab.hostile, canary_gitlab.cleanup
    ),
}


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform")
    parser.add_argument("campaign")
    parser.add_argument("action", choices=REQUIRED_OPTIONS)
    parser.add_argument("--workdir", type=Path, required=True)
    for option in sorted({name for names in REQUIRED_OPTIONS.values() for name in names}):
        parser.add_argument(f"--{option.replace('_', '-')}")
    args = parser.parse_args(argv)
    campaign = CAMPAIGNS.get((args.platform, args.campaign))
    if campaign is None:
        parser.error(f"unknown campaign {args.platform} {args.campaign}")
    missing = [name for name in REQUIRED_OPTIONS[args.action] if not getattr(args, name)]
    if missing:
        parser.error(f"{args.action} needs {', '.join(missing)}")

    if args.action == "create":
        args.workdir.mkdir(parents=True, exist_ok=True)
        campaign.create(args)
        return 0
    state = read_state(args.workdir)
    if args.action == "cleanup":
        # No state means that create failed before it changed the demo.
        if state is not None:
            campaign.cleanup(state)
        return 0
    if state is None:
        parser.error("run needs the state that create wrote")
    return run_steps(
        campaign.steps(state, args.workdir, time.monotonic() + TIMEOUT_SECONDS),
        platform=args.platform,
        campaign=args.campaign,
        state=state,
        summary_out=args.summary_out,
    )


if __name__ == "__main__":
    raise SystemExit(cli())
