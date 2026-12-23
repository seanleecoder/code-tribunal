"""Load a configuration that selects a paused seat.

Prepare rejects paused seats (COMPAT-015), but they stay registered, so tests of
the machinery behind prepare still cover every seat. Tests of prepare's own policy
must call ``load_config`` directly.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

from ai_review.config import ReviewConfig, load_config


def load_config_allowing_paused(path: str | Path) -> ReviewConfig:
    with mock.patch("ai_review.config.PAUSED_REVIEWERS", frozenset()):
        return load_config(path)
