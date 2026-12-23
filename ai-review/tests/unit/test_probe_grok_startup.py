import io
import json
import subprocess
import sys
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


def acp_wire(messages):
    return io.BytesIO(
        b"".join(json.dumps({"jsonrpc": "2.0", **msg}).encode() + b"\n" for msg in messages)
    )


def acp_replies(stage="critique"):
    return [
        {"id": 1, "result": {"protocolVersion": 1, "authMethods": [{"id": "xai.api_key"}]}},
        {"id": 2, "result": {}},
        {"id": 3, "result": {"sessionId": "s1"}},
        {
            "method": "session/update",
            "params": {
                "sessionId": "s1",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": probe.ANSWERS[stage]},
                },
            },
        },
        {"id": 4, "result": {"stopReason": "end_turn"}},
    ]


@pytest.mark.parametrize("stage", ["review", "critique"])
def test_acp_session_registers_only_its_fixed_server(stage) -> None:
    class Client(io.BytesIO):
        def close(self):
            self.messages = [json.loads(line) for line in self.getvalue().splitlines()]
            super().close()

    client = Client()
    root = Path("/snapshot") if stage == "review" else None
    updates = probe.acp_exchange(acp_wire(acp_replies(stage)), client, root)
    init, auth, new, prompt = client.messages
    assert init["params"]["clientCapabilities"] == {}
    assert auth["params"]["methodId"] == "xai.api_key"
    assert prompt["params"] == {
        "sessionId": "s1",
        "prompt": [{"type": "text", "text": probe.PROMPT}],
    }
    servers = new["params"]["mcpServers"]
    if root:
        assert servers == [
            {
                "name": "repo",
                "command": "/usr/local/bin/python3",
                "args": ["-I", probe.REPO_SERVER, "--root", "/snapshot"],
                "env": [],
            }
        ]
        with pytest.raises(ValueError):
            probe.check_acp_updates(updates, stage, "marker")
    else:
        assert servers == []
        probe.check_acp_updates(updates, stage, "marker")


def test_acp_rejects_truncation_ambiguity_and_wrong_session() -> None:
    ok = acp_replies()
    for messages in (
        ok[:-1],
        ok + [ok[-1]],
        [ok[1]],
        [dict(ok[0], error={})],
        [dict(ok[0], result={"protocolVersion": 1, "authMethods": [{"id": "cached_token"}]})],
        [*ok[:3], dict(ok[3], params=dict(ok[3]["params"], sessionId="other")), ok[-1]],
        [*ok[:-1], {"id": 4, "result": {"stopReason": "cancelled"}}],
    ):
        with pytest.raises(probe.AcpFailure):
            probe.acp_exchange(acp_wire(messages), io.BytesIO(), None)
    with pytest.raises(probe.AcpFailure, match="oversized"):
        probe.acp_exchange(io.BytesIO(b"x" * (1024 * 1024 + 1)), io.BytesIO(), None)


@pytest.mark.parametrize(
    "method", ["session/request_permission", "fs/read_text_file", "terminal/create"]
)
def test_acp_declines_delegated_access(method) -> None:
    client = io.BytesIO()
    messages = [*acp_replies()[:3], {"id": 97, "method": method, "params": {}}]
    with pytest.raises(probe.AcpFailure, match="delegated"):
        probe.acp_exchange(acp_wire(messages), client, None)
    reply = json.loads(client.getvalue().splitlines()[-1])
    assert reply["id"] == 97
    if method == "session/request_permission":
        assert reply["result"]["outcome"]["outcome"] == "cancelled"
    else:
        assert reply["error"]["code"] == -32601


def test_acp_requires_matching_server_tool_and_successful_content() -> None:
    start = {
        "sessionUpdate": "tool_call",
        "toolCallId": "call_fixture",
        "name": "repo__read_file",
        "rawInput": {"path": "fixture.txt"},
    }
    end = {
        "sessionUpdate": "tool_call_update",
        "toolCallId": "call_fixture",
        "status": "completed",
        "rawOutput": {"content": "1\tmarker"},
    }
    answer = acp_replies("review")[3]["params"]["update"]
    probe.check_acp_updates([start, end, answer], "review", "marker")
    for invalid in (
        [start, end, end],
        [end],
        [start],
        [dict(start, name="Read"), end],
        [dict(start, rawInput={}), end],
        [start, dict(end, toolCallId="other")],
        [start, dict(end, status="failed")],
        [start, dict(end, rawOutput={"isError": True, "content": "marker"})],
        [start, dict(end, rawOutput={})],
    ):
        with pytest.raises(ValueError):
            probe.check_acp_updates([*invalid, answer], "review", "marker")
    with pytest.raises(ValueError, match="unexpected"):
        probe.check_acp_updates([start, end], "critique", "marker")
    call = {
        "id": "call_fixture",
        "function": {"name": start["name"], "arguments": json.dumps(start["rawInput"])},
    }
    data = json.dumps({"messages": [{"role": "assistant", "tool_calls": [call]}]}).encode()
    probe.check_acp_provider_call([("", "", data)])
    with pytest.raises(ValueError):
        probe.check_acp_provider_call([("", "", data.replace(b"call_fixture", b"other"))])


def test_acp_driver_stall_is_bounded_by_the_image_runner(tmp_path) -> None:
    from ai_review.adapter_process import _run_adapter_process

    # A local Python stand-in only. Never invoke an installed CLI.
    (tmp_path / "grok").symlink_to(sys.executable)
    stub = "import sys, time; print('stdio') if '--help' in sys.argv else time.sleep(20)"
    with pytest.raises(subprocess.TimeoutExpired):
        _run_adapter_process(
            [sys.executable, "-I", probe.__file__, "--acp-driver", "-", "-c", stub],
            {
                "PATH": str(tmp_path),
                "XAI_API_KEY": probe.DUMMY,
                "GROK_XAI_API_BASE_URL": "http://127.0.0.1:1/v1",
            },
            timeout_seconds=1,
            cwd=tmp_path,
        )


def test_acp_distinguishes_session_error_from_a_mismatched_response() -> None:
    error = {"code": -32602, "message": "missing model private-value", "data": "private-value"}
    for message, expected in (
        ({"id": 3, "error": error}, "ACP error -32602 during session/new"),
        ({"id": 7, "error": error}, "mismatched ACP reply ID"),
        ({"method": "other", "result": {}}, "ambiguous ACP notification"),
    ):
        with pytest.raises(probe.AcpFailure, match=expected) as exc:
            probe.acp_exchange(acp_wire([*acp_replies()[:2], message]), io.BytesIO(), None)
        assert "private-value" not in str(exc.value)


def test_acp_one_way_notifications_do_not_replace_responses_or_grant_access() -> None:
    replies = acp_replies()
    notice = {"method": "_vendor/progress", "params": {"message": "ignored"}}
    wire = acp_wire([*replies[:2], notice, *replies[2:], notice])
    updates = probe.acp_exchange(wire, io.BytesIO(), None)
    assert updates == [replies[3]["params"]["update"]]
    for messages in (
        [*replies[:2], notice],
        [*replies[:2], dict(notice, id=22), *replies[2:]],
        [*replies[:2], replies[3], *replies[2:]],
        [*replies, replies[3]],
    ):
        with pytest.raises(probe.AcpFailure):
            probe.acp_exchange(acp_wire(messages), io.BytesIO(), None)


@pytest.mark.parametrize("stage", ["review", "critique"])
def test_acp_truncated_prompt_fails_even_with_expected_tools(stage, capsys) -> None:
    tools = probe.REPO_TOOLS if stage == "review" else ()
    with pytest.raises(ValueError, match="full prompt missing"):
        probe.check_requests(
            [request(probe.PROMPT[:150000], tools)], stage, probe.PROMPT, mcp=stage == "review"
        )
    assert "matches expected set True" in capsys.readouterr().out


def test_landlock_profile_limits_reads_without_requiring_bubblewrap() -> None:
    profile = tomllib.loads(probe.SANDBOX_CONFIG)["profiles"][probe.SANDBOX_PROFILE]
    assert profile["extends"] == "strict"
    # A deny list needs Bubblewrap. No grant may cover the excluded directories.
    assert "deny" not in profile
    assert profile["read_write"] == [probe.RUNTIME_DIR]


def test_landlock_probe_requires_an_enforced_event(tmp_path) -> None:
    log = tmp_path / ".grok/sessions/sandbox-events.jsonl"
    with pytest.raises(ValueError, match="enforced"):
        probe.check_sandbox_applied(tmp_path)
    log.parent.mkdir(parents=True)
    event = {"profile": probe.SANDBOX_PROFILE, "enforced": True}
    for invalid in ({**event, "enforced": False}, {**event, "profile": "strict"}):
        log.write_text(json.dumps(invalid) + "\n")
        with pytest.raises(ValueError, match="enforced"):
            probe.check_sandbox_applied(tmp_path)
    log.write_text(json.dumps(event) + "\n")
    probe.check_sandbox_applied(tmp_path)


def test_landlock_denial_must_come_from_the_kernel() -> None:
    def outcome(content):
        body = {"messages": [{"role": "tool", "tool_call_id": "call_fixture", "content": content}]}
        return [("/v1/chat/completions", "", json.dumps(body).encode())]

    def check(content):
        probe.check_outcome(outcome(content), "", "secret", "Read", True, sandboxed=True)

    check("Permission denied (os error 13)")
    for content, reason in (
        ("secret", "excluded fixture"),
        ("Tool `Read` was not executed: Denied by permission policy", "kernel"),
        ("file not found", "kernel"),
    ):
        with pytest.raises(ValueError, match=reason):
            check(content)
