import json
import tomllib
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
        f"<user_query>\n{probe.PROMPT[:8000]}\n</user_query>",
        ("session_title",),
        system="You are tasked with generating the session title.",
    )
    with pytest.raises(ValueError, match="title request content"):
        probe.check_requests([title, request()], "critique", "short")
    for stage in ("review", "critique"):
        with pytest.raises(ValueError, match="unexpected inference"):
            probe.check_requests([title], stage, probe.PROMPT)
    probe.check_requests([title, request()], "critique", probe.PROMPT)
    with pytest.raises(ValueError, match="full prompt"):
        probe.check_requests([title, request("prefix")], "critique", probe.PROMPT)


def test_scripted_completion_requires_the_answer_and_terminal_success() -> None:
    answer = {"type": "text", "text": probe.ANSWERS["critique"]}
    assistant = json.dumps({"type": "assistant", "message": {"content": [answer]}})
    result = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    stream = f"{assistant}\n{result}"
    probe.check_success(stream, "critique", Path("unused"), "sentinel")
    for invalid in (
        assistant,
        result,
        f"{stream}\n{result}",
        f"{assistant}\n{stream}",
        f"{result}\n{assistant}",
        stream.replace("critiques", "findings"),
        stream.replace("false", "true"),
        '{"type":"tool_call"}\n' + stream,
    ):
        with pytest.raises(ValueError):
            probe.check_success(invalid, "critique", Path("unused"), "sentinel")


def test_fixture_telemetry_must_match_the_actual_read() -> None:
    path = "/root/fixture.txt"
    read = {"args": {"path": path}}
    call = {
        "type": "tool_call",
        "call_id": "call_fixture",
        "tool_call": {"readToolCall": read},
    }
    start = json.dumps({**call, "subtype": "started"})
    read["result"] = {"success": {"path": path, "content": "marker\n"}}
    end = json.dumps({**call, "subtype": "completed"})
    answer = {"type": "text", "text": probe.ANSWERS["review"]}
    assistant = json.dumps({"type": "assistant", "message": {"content": [answer]}})
    result = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    stream = f"{start}\n{end}\n{assistant}\n{result}"
    probe.check_success(stream, "review", Path(path), "marker")
    for invalid in (
        stream.replace(start, ""),
        stream.replace("call_fixture", "other", 1),
        stream.replace(path, "/other/path"),
        stream.replace("marker", ""),
    ):
        with pytest.raises(ValueError):
            probe.check_success(invalid, "review", Path(path), "marker")

    read["result"] = {"error": {"errorMessage": "Permission denied"}}
    refusal = json.dumps({**call, "subtype": "completed"})
    probe.check_success(stream.replace(end, refusal), "review", Path(path), "marker", blocked=True)
    for invalid in (end, refusal.replace("Permission denied", "File missing")):
        with pytest.raises(ValueError, match="permission denial"):
            probe.check_success(
                stream.replace(end, invalid), "review", Path(path), "marker", blocked=True
            )


def test_provider_must_receive_one_correlated_result_and_no_excluded_content() -> None:
    def outcome(content, call_id="call_fixture"):
        message = {"role": "tool", "content": content, "tool_call_id": call_id}
        return "", "", json.dumps({"messages": [message]}).encode()

    denial = outcome("Tool `Read` was not executed: Denied by permission policy")
    success = outcome("needle marker")
    probe.check_outcome([denial], "", "marker", "Read", blocked=True)
    probe.check_outcome([success], "", "marker", "Grep", blocked=False)
    for requests in (
        [],
        [denial, denial],
        [outcome("Permission denied")],
        [success],
        [request("marker"), denial],
    ):
        with pytest.raises(ValueError):
            probe.check_outcome(requests, "", "marker", "Read", blocked=True)
    with pytest.raises(ValueError, match="excluded fixture"):
        probe.check_outcome([denial], "marker", "marker", "Read", blocked=True)
    for invalid in (denial, outcome("marker", "different")):
        with pytest.raises(ValueError):
            probe.check_outcome([invalid], "", "marker", "Grep", blocked=False)


def test_grep_stream_requires_the_search_arguments_and_matched_line() -> None:
    arguments = {"path": "/snapshot", "pattern": "needle", "output_mode": "content"}
    function = {"name": "grep", "arguments": json.dumps(arguments)}
    event = {"type": "tool_call", "call_id": "call_fixture", "tool_call": {"function": function}}
    start = json.dumps({**event, "subtype": "started"})
    function["result"] = {
        "success": {
            "type": "GrepSearch",
            "match_count": 1,
            "exit_code": 0,
            "file_matches": [
                {
                    "path": "/snapshot/fixture.txt",
                    "matches": [{"line_number": 1, "content": "needle marker"}],
                }
            ],
        }
    }
    end = json.dumps({**event, "subtype": "completed"})
    answer = {"type": "text", "text": probe.ANSWERS["review"]}
    assistant = json.dumps({"type": "assistant", "message": {"content": [answer]}})
    result = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    stream = f"{start}\n{end}\n{assistant}\n{result}"
    probe.check_success(stream, "review", Path("/snapshot"), "marker", "Grep")
    for field in ("fixture.txt", "needle", "marker", "grep", "/snapshot"):
        with pytest.raises(ValueError):
            probe.check_success(
                stream.replace(field, "different", 1), "review", Path("/snapshot"), "marker", "Grep"
            )


def test_mcp_probe_pins_the_packaged_server_and_exclusive_tool_list() -> None:
    root = Path("/snapshot")
    assert tomllib.loads(probe.repo_config(root)) == {
        "mcp_servers": {
            "repo": {
                "command": "/usr/local/bin/python3",
                "args": [
                    "-I",
                    "/opt/ai-review/src/ai_review/codex_repo_tools.py",
                    "--root",
                    str(root),
                ],
                "env": {},
            }
        }
    }
    names = ("repo__read_file", "repo__grep", "repo__list_dir")
    review = request(tools=names)
    probe.check_requests([review], "review", probe.PROMPT, mcp=True)
    for invalid in ((), names[:2], names + ("Read",), names + ("use_tool",), names + names):
        with pytest.raises(ValueError):
            probe.check_requests([request(tools=invalid)], "review", probe.PROMPT, mcp=True)
    with pytest.raises(ValueError, match="critique"):
        probe.check_requests([review], "critique", probe.PROMPT, mcp=True)


def test_mcp_probe_detects_server_refusal_without_reprinting_logs(tmp_path, capsys) -> None:
    message = "refusing to start with unexpected environment: ['XAI_API_KEY', 'GROK_HOME']"
    probe.check_server_refusal(tmp_path, "")
    with pytest.raises(ValueError, match="refused its environment"):
        probe.check_server_refusal(tmp_path, message)
    (tmp_path / "repo.stderr.log").write_text("private diagnostic\n" + message + "\n")
    with pytest.raises(ValueError, match="refused its environment"):
        probe.check_server_refusal(tmp_path, "")
    output = capsys.readouterr().out
    assert "private diagnostic" not in output
    assert "XAI_API_KEY named True" in output


def test_mcp_probe_requires_correlated_direct_read_evidence() -> None:
    args = {"path": "fixture.txt"}
    function = {"name": "repo__read_file", "arguments": json.dumps(args)}
    call = {"type": "tool_call", "call_id": "call_fixture", "tool_call": {"function": function}}
    start = json.dumps({**call, "subtype": "started"})
    function["result"] = {"success": {"content": "1\tmarker"}}
    end = json.dumps({**call, "subtype": "completed"})
    answer = {"type": "text", "text": probe.ANSWERS["review"]}
    assistant = json.dumps({"type": "assistant", "message": {"content": [answer]}})
    result = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    stream = f"{start}\n{end}\n{assistant}\n{result}"
    fixture = Path("/snapshot/fixture.txt")
    probe.check_success(stream, "review", fixture, "marker", "repo__read_file")
    function["result"]["error"] = {"errorMessage": "failed"}
    ambiguous = json.dumps({**call, "subtype": "completed"})
    with pytest.raises(ValueError, match="unambiguous repo content"):
        probe.check_success(
            stream.replace(end, ambiguous), "review", fixture, "marker", "repo__read_file"
        )
    for field in ("fixture.txt", "marker", "call_fixture", "repo__read_file"):
        with pytest.raises(ValueError):
            probe.check_success(
                stream.replace(field, "different", 1),
                "review",
                fixture,
                "marker",
                "repo__read_file",
            )
