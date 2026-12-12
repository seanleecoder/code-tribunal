import json
from pathlib import Path

import pytest

from tests.support.repository_script import load_repository_script

probe = load_repository_script(
    "probe_grok_startup", Path(__file__).resolve().parents[3] / "scripts/probe_grok_startup.py"
)


def request(content=probe.PROMPT, tools=(), model=probe.MODEL, system="review"):
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
        "tools": [{"type": "function", "function": {"name": name}} for name in tools],
    }
    return "/v1/chat/completions", f"Bearer {probe.DUMMY}", json.dumps(body).encode()


def test_grok_probe_checks_the_model_prompt_and_stage_specific_tool_surface() -> None:
    assert len(probe.PROMPT.encode()) == 500_000
    allowed = ("Read", "Grep")
    review = request(tools=allowed)
    probe.check_requests([review], "review", probe.PROMPT)
    probe.check_requests([request()], "critique", probe.PROMPT)
    with pytest.raises(ValueError, match="critique"):
        probe.check_requests([review], "critique", probe.PROMPT)
    for invalid in (
        request(),
        request(tools=allowed, model="auto"),
        request(probe.PROMPT[:99000], allowed),
        request("short", allowed, system=probe.PROMPT),
        request(tools=(*allowed, "Bash")),
        (review[0], "Bearer wrong", review[2]),
    ):
        with pytest.raises(ValueError):
            probe.check_requests([invalid], "review", probe.PROMPT)


def test_title_generation_cannot_stand_in_for_either_stage() -> None:
    title = request(
        "prefix", ("session_title",), system="You are tasked with generating the session title."
    )
    for stage in ("review", "critique"):
        with pytest.raises(ValueError, match="unexpected inference"):
            probe.check_requests([title], stage, probe.PROMPT)
    probe.check_requests([title, request()], "critique", probe.PROMPT)
    with pytest.raises(ValueError, match="full prompt"):
        probe.check_requests([title, request("prefix")], "critique", probe.PROMPT)


def test_scripted_completion_requires_the_answer_and_terminal_success() -> None:
    answer = {"type": "text", "text": probe.ANSWERS["critique"]}
    assistant = json.dumps({"type": "assistant", "message": {"content": [answer]}})
    result = json.dumps({"type": "result", "is_error": False})
    stream = f"{assistant}\n{result}"
    probe.check_success(stream, "critique", "sentinel")
    for invalid in (
        assistant,
        result,
        f"{stream}\n{result}",
        f"{result}\n{assistant}",
        stream.replace("critiques", "findings"),
        stream.replace("false", "true"),
        '{"type":"tool_call"}\n' + stream,
    ):
        with pytest.raises(ValueError):
            probe.check_success(invalid, "critique", "sentinel")
