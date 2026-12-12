from pathlib import Path

import pytest

from tests.support.repository_script import load_repository_script

probe = load_repository_script(
    "probe_grok_startup", Path(__file__).resolve().parents[3] / "scripts/probe_grok_startup.py"
)


def test_grok_probe_checks_the_model_prompt_and_stage_specific_tool_surface() -> None:
    assert len(probe.PROMPT.encode()) == 500_000
    body = {"model": probe.MODEL, "messages": [{"role": "user", "content": probe.PROMPT}]}
    read = {"type": "function", "function": {"name": "read_file"}}
    review = {**body, "tools": [read]}
    probe.check_request(review, "review")
    probe.check_request(body, "critique")
    with pytest.raises(ValueError, match="critique"):
        probe.check_request(review, "critique")
    for invalid in (
        body,
        {**review, "model": "auto"},
        {**review, "messages": []},
        {**review, "tools": [read, {"type": "function", "name": "run_terminal_cmd"}]},
        {**review, "tools": [read, {"type": "web_search"}]},
    ):
        with pytest.raises(ValueError):
            probe.check_request(invalid, "review")
