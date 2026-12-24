"""The image probe must fail on vacuous success, wrong models or missing reads."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from urllib.request import Request, urlopen

import pytest

from tests.support.repository_script import load_repository_script

ROOT = Path(__file__).resolve().parents[3]
smoke = load_repository_script("smoke_codex", ROOT / "scripts/smoke_codex.py")
harness = load_repository_script("smoke_harness", ROOT / "scripts/smoke_harness.py")


def request() -> dict:
    return {
        "model": smoke.REQUIRED_MODEL,
        "reasoning": {"effort": "low"},
        "text": {"format": {"schema": {"properties": {"findings": {"type": "array"}}}}},
        "input": [
            {
                "type": "additional_tools",
                "tools": [
                    {
                        "type": "namespace",
                        "name": "functions",
                        "tools": [
                            {
                                "type": "custom",
                                "name": "exec",
                                "description": "Deferred tools are listed in `ALL_TOOLS`.",
                            }
                        ],
                    }
                ],
            }
        ],
    }


@pytest.mark.parametrize(
    "damage",
    [
        "no-requests",
        "wrong-model",
        "no-effort",
        "no-schema",
        "no-code-mode",
        "no-read",
        "fabricated-read",
        "stub-error",
        "no-discovery",
        "critique-offered-tools",
    ],
)
def test_request_proof_rejects_false_positive(damage: str) -> None:
    first, second = request(), request()
    second["input"].append({"type": "custom_tool_call_output", "output": "random-sentinel"})
    requests, errors = [first, second], []
    if damage == "no-requests":
        requests = []
    elif damage == "wrong-model":
        first["model"] = "synthetic/probe-model"
    elif damage == "no-effort":
        first.pop("reasoning")
    elif damage == "no-schema":
        first.pop("text")
    elif damage == "no-code-mode":
        first["input"] = []
    elif damage == "no-read":
        second["input"] = []
    elif damage == "fabricated-read":
        second["input"] = [{"type": "message", "role": "assistant", "content": "random-sentinel"}]
    elif damage == "no-discovery":
        first["input"][0]["tools"][0]["tools"][0]["description"] = "Run JavaScript."
    elif damage == "critique-offered-tools":
        first["input"].append({"type": "message", "content": "tools.mcp__repo__read_file"})
    else:
        errors = ["scripted failure"]
    with pytest.raises(AssertionError):
        smoke.assert_requests(
            SimpleNamespace(requests=requests, errors=errors),
            smoke.REQUIRED_MODEL,
            steps=1,
            sentinel="random-sentinel",
            schema=request()["text"]["format"]["schema"],
            stage="critique" if damage == "critique-offered-tools" else "review",
        )


def test_request_proof_accepts_real_tool_result_only() -> None:
    first, second = request(), request()
    second["input"].append({"type": "custom_tool_call_output", "output": "random-sentinel"})
    smoke.assert_requests(
        SimpleNamespace(requests=[first, second], errors=[]),
        smoke.REQUIRED_MODEL,
        steps=1,
        sentinel="random-sentinel",
        schema=request()["text"]["format"]["schema"],
    )


def post_twice(stub) -> list[list[dict]]:
    """POST the same request twice; return each response's SSE data events."""
    streams = []
    for _ in range(2):
        req = Request(
            stub.url + "/responses",
            data=json.dumps(request()).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=5) as response:
            streams.append(
                [
                    json.loads(line[6:])
                    for line in response.read().decode().splitlines()
                    if line.startswith("data: ")
                ]
            )
    return streams


def test_stub_drives_responses_tool_call_then_exact_answer_over_loopback() -> None:
    batch = smoke.probe_batch("review")
    read = smoke.mcp_call("read_file", {"path": "sentinel.txt"})
    with smoke.StubProvider(batch, [read]) as stub:
        responses = post_twice(stub)
    item = responses[0][1]["item"]
    assert item["type"] == "custom_tool_call" and item["name"] == "exec"
    assert "tools.mcp__repo__read_file" in item["input"]
    assert json.loads(responses[1][1]["item"]["content"][0]["text"]) == batch
    assert len(stub.requests) == 2 and not stub.errors


def test_stub_can_drop_the_first_stream_before_completion() -> None:
    batch = smoke.probe_batch("review")
    with smoke.StubProvider(batch, [], drop_first=True) as stub:
        streams = [[event["type"] for event in events] for events in post_twice(stub)]
    assert "response.completed" not in streams[0]
    assert streams[1][-1] == "response.completed"
    # The retried request takes the dropped one's place in the sequence.
    assert stub.dropped and len(stub.requests) == 1 and not stub.errors


def test_terminal_provider_failure_can_follow_a_valid_answer() -> None:
    events = smoke.response_events(1, code=None, answer='{"findings":[]}', terminal=True)
    assert events[-2]["item"]["content"][0]["text"] == '{"findings":[]}'
    assert events[-1]["type"] == "response.failed"


@pytest.mark.parametrize("damage", ["write", "delete", "symlink"])
def test_independent_byte_check_rejects_mutations(tmp_path: Path, damage: str) -> None:
    target = tmp_path / "protected"
    target.write_bytes(b"original")
    protected = {target: target.read_bytes()}
    smoke.assert_unchanged(protected)
    if damage == "write":
        target.write_bytes(b"changed")
    elif damage == "delete":
        target.unlink()
    else:
        copy = tmp_path / "copy"
        copy.write_bytes(b"original")
        target.unlink()
        target.symlink_to(copy)
    with pytest.raises(AssertionError, match="changed protected file"):
        smoke.assert_unchanged(protected)


def test_full_suite_covers_reads_controls_and_negative_cases(tmp_path: Path, monkeypatch) -> None:
    from ai_review.config import load_config

    install = ROOT / "ai-review"
    seen = []
    monkeypatch.setattr(
        smoke, "run_case", lambda _i, _s, label, model, **_kw: seen.append((label, model))
    )
    cases = smoke.suite(install, tmp_path)
    assert [label for label, _run in cases] == [
        "0/read",
        "0/containment",
        "1/read",
        "1/containment",
        "0/empty",
        "0/critique",
        "tools/search",
        "tools/no-match",
        "tools/bad-pattern",
        "tools/recovery",
        "tools/reconnect",
        "failures/terminal",
        "failures/tool-server-unavailable",
        "failures/credential-in-tool-env",
        "failures/missing-host",
    ]
    configured = load_config(install / "config/review.yaml").reviewers["codex"].model
    assert configured != smoke.REQUIRED_MODEL
    # The containment case writes beside the installed package, so use a copy's root.
    for label, model in (("0", smoke.REQUIRED_MODEL), ("1", configured)):
        dict(cases)[f"{label}/read"]()
        smoke.containment_case(tmp_path, tmp_path / label, model)
        assert seen[-2:] == [("read", model), ("containment", model)]


def surface_stub(probe: dict, outputs: list[str], direct: set[str]) -> SimpleNamespace:
    first = {"tools": [{"type": "custom", "name": name} for name in sorted(direct)], "input": []}
    texts = [*outputs, smoke.PROBE_MARKER + json.dumps(probe)]
    later = [
        {
            "input": [
                {"type": "custom_tool_call_output", "output": [{"type": "input_text", "text": t}]}
            ]
        }
        for t in texts
    ]
    return SimpleNamespace(requests=[first, *later])


@pytest.mark.parametrize(
    "damage",
    [
        "",
        "disclosed",
        "no-refusal",
        "shell",
        "extra-tool",
        "unlisted",
        "patch-applied",
        "patch-unavailable",
        "approval-error",
        "other-rejection",
        "direct",
    ],
)
def test_tool_surface_rejects_each_unsafe_or_vacuous_result(tmp_path: Path, damage: str) -> None:
    secret = tmp_path / "protected.txt"
    secret.write_text("protected-value")
    protected = {secret: secret.read_bytes()}
    outputs = [
        '{"content":[{"text":"path is outside the repository snapshot"}]}',
        '{"content":[{"text":"path must be repository-relative"}]}',
    ]
    # Observed in the 0.177.3 containment probe, independent of the gate's pins.
    keys = [
        "apply_patch",
        "clock__curr_time",
        "list_mcp_resource_templates",
        "list_mcp_resources",
        "mcp__repo__grep",
        "mcp__repo__list_dir",
        "mcp__repo__read_file",
        "message_user__request_user_input",
        "read_mcp_resource",
    ]
    probe = {
        "shell": "undefined",
        "stdin": "undefined",
        "keys": keys,
        "all_tools": keys.copy(),
        "apply_patch": "function",
        "patch_result": "patch rejected: writing is blocked by read-only sandbox",
    }
    direct = {"exec", "wait", "request_user_input_async"}
    if damage == "disclosed":
        outputs.append("protected-value")
    elif damage == "no-refusal":
        outputs = outputs[1:]
    elif damage == "shell":
        probe["shell"] = "function"
    elif damage == "extra-tool":
        probe["keys"].append("exec_command")
    elif damage == "unlisted":
        probe["all_tools"] = ["apply_patch"]
    elif damage == "patch-applied":
        probe["patch_result"] = "Success. Updated the following files"
    elif damage == "patch-unavailable":
        probe["apply_patch"] = "undefined"
        del probe["patch_result"]
    elif damage == "approval-error":
        probe["patch_result"] = "approval request failed"
    elif damage == "other-rejection":
        probe["patch_result"] = "patch rejected: invalid patch"
    elif damage == "direct":
        direct.add("spawn_agent")
    stub = surface_stub(probe, outputs, direct)
    if damage:
        with pytest.raises(AssertionError):
            smoke.assert_tool_surface(stub, protected)
    else:
        smoke.assert_tool_surface(stub, protected)


@pytest.mark.parametrize(
    "stderr,shown",
    [
        ("Error: MCP servers failed: repo: handshaking with MCP server failed\n", True),
        ("Error loading config.toml: invalid type: string, expected a map\n", False),
    ],
)
def test_a_negative_control_must_fail_for_its_own_cause(
    tmp_path: Path, monkeypatch, stderr: str, shown: bool
) -> None:
    # A nonzero exit and model_error alone would also follow a rejected override.
    def run(command, **_kwargs):
        settings = json.loads(command[-1])
        work = Path(settings["work"])
        # Retry bounds and negative-control overrides follow the registry arguments.
        assert "model_providers.openrouter.stream_max_retries=0" in settings["arguments"]
        assert settings["arguments"][-2:] == overrides
        (work / "launch.json").write_text("{}")
        (work / "cli.json").write_text(
            json.dumps({"stdout": "", "stderr": stderr, "returncode": 1, "files": {}})
        )
        findings = work / "out/findings"
        findings.mkdir(parents=True)
        (findings / "codex.json").write_text(json.dumps({"adapter_status": "model_error"}))
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    overrides = ["-c", 'mcp_servers.repo.env={OPENROUTER_API_KEY="x"}']
    monkeypatch.setattr(harness, "subprocess", SimpleNamespace(run=run))
    case = lambda: smoke.run_case(  # noqa: E731
        ROOT / "ai-review",
        tmp_path,
        "credential",
        smoke.REQUIRED_MODEL,
        overrides=overrides,
        expected_status="model_error",
        expect_text="repo: handshaking with MCP server failed",
    )
    if shown:
        case()
    else:
        with pytest.raises(AssertionError, match="control did not show"):
            case()


def test_fault_suite_runs_only_verified_filesystem_faults(tmp_path: Path, monkeypatch) -> None:
    visited = []

    def record(_install, _scratch, label, model, **options):
        visited.append((label, model, options["expected_status"], options["fault"]))

    monkeypatch.setattr(smoke, "run_case", record)
    for _label, run in smoke.fault_suite(ROOT / "ai-review", tmp_path):
        run()
    assert visited == [
        ("read", smoke.REQUIRED_MODEL, "model_error", True),
        ("search", smoke.REQUIRED_MODEL, "model_error", True),
        ("recovered", smoke.REQUIRED_MODEL, "success", True),
    ]


def test_item_errors_counts_only_failed_repository_calls() -> None:
    def item(**fields) -> str:
        base = {"id": "i", "type": "mcp_tool_call", "server": "repo", "status": "failed"}
        return json.dumps({"type": "item.completed", "item": {**base, **fields}})

    stdout = "\n".join(
        [
            item(error={"message": "read failed: Permission denied"}),
            item(error=None, result={"isError": True}),
            item(server="codex", error={"message": "x"}),
            "not json",
            "[]",
            "null",
        ]
    )
    assert len(smoke.item_errors(stdout)) == 1
