#!/usr/bin/env python3
"""Exercise the real Claude reviewer against a scripted loopback Messages provider.

Run by ``smoke_image.sh``; ``smoke_harness.py`` holds the shared plumbing. Only
the child's ANTHROPIC_BASE_URL is redirected.

Each case scripts repository calls, each sent only after the previous call's
tool_result came back, then the same valid answer through StructuredOutput.

- ``stock`` profile (default container): Read, Grep and Glob return the
  snapshot-only sentinel, and a critique is offered no repository tool.
- ``faults`` profile (uid 0 without DAC_OVERRIDE and DAC_READ_SEARCH): a matched
  Read control, then a Read of the copied sentinel at mode 000. The CLI must
  report the path-specific EACCES and still supply the scripted answer, and the
  runner must record ``model_error`` for repository-tool health. Missing-file,
  no-match, missing-path Grep and Glob, invalid-pattern, invalid-input and
  recovered runs stay ``success``. A Read outside the root is refused, so a run
  with no other call is ``model_error`` too.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from smoke_harness import (
    UNREADABLE,
    Cases,
    LoopbackProvider,
    Reply,
    main,
    prepare_inputs,
    run_adapter,
    sse,
)

REPOSITORY_TOOLS = frozenset({"Read", "Grep", "Glob"})
ANSWER_ID = "toolu_smoke_answer"
MAX_REQUESTS = 16
# The stub's final answer for each stage, identical in every case.
BATCHES: dict[str, dict[str, Any]] = {"review": {"findings": []}, "critique": {"critiques": []}}
# The runner's diagnostic when every repository attempt failed: the fault's cause.
TOOL_HEALTH_FAILURE = "Claude repository-tool attempts all failed operationally"
# Resolved against the copied root after the runner creates it.
Arguments = Callable[[str, str], dict[str, Any]]


def step_id(index: int) -> str:
    return f"toolu_smoke_{index}"


def eacces_witness(text: str, path: str) -> bool:
    """A Claude-authored filesystem error naming the operation, EACCES and the path."""
    pattern = rf"EACCES: permission denied, (?:open|read|stat|lstat|access) '{re.escape(path)}'"
    return re.search(pattern, text) is not None


def tool_names(request: dict[str, Any]) -> list[str]:
    return [str(t.get("name")) for t in request.get("tools") or [] if isinstance(t, dict)]


def blocks(request: dict[str, Any], role: str, kind: str) -> list[dict[str, Any]]:
    found = []
    for message in request.get("messages") or []:
        if isinstance(message, dict) and message.get("role") == role:
            content = message.get("content")
            if isinstance(content, list):
                found.extend(b for b in content if isinstance(b, dict) and b.get("type") == kind)
    return found


class StubProvider(LoopbackProvider):
    """Scripted Messages API: each call only after the previous call's result.

    ``steps`` is called per request: call arguments name the copied root, which
    exists only once the runner has prepared it.
    """

    base_path = "/api"

    def __init__(
        self, steps: Callable[[], list[tuple[str, dict[str, Any]]]], answer: dict[str, Any]
    ) -> None:
        super().__init__()
        self.steps, self.answer = steps, answer

    def reply(self, path: str, request: dict[str, Any]) -> Reply:
        if path.endswith("/v1/messages/count_tokens"):
            return 200, "application/json", b'{"input_tokens": 1}'
        if not path.endswith("/v1/messages"):
            return 404, "application/json", b"{}"
        if len(self.requests) >= MAX_REQUESTS:
            raise ValueError("request cap exceeded")
        self.requests.append(request)
        content, stop = self.step(request)
        index = len(self.requests)
        if request.get("stream"):
            return sse(message_events(request, content, stop, index))
        body = json.dumps(message(request, content, stop, index)).encode()
        return 200, "application/json", body

    def step(self, request: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
        tools = tool_names(request)
        if not tools:
            # A side request (title, quota or similar) that offers no tools.
            return [{"type": "text", "text": "OK"}], "end_turn"
        used = {u.get("id") for u in blocks(request, "assistant", "tool_use")}
        answered = {r.get("tool_use_id") for r in blocks(request, "user", "tool_result")}
        for index, (tool, arguments) in enumerate(self.steps()):
            if step_id(index) in used:
                if step_id(index) not in answered:
                    raise ValueError(f"request lacks the tool_result for step {index}")
                continue
            if tool not in tools:
                raise ValueError(f"{tool} was not offered: {tools}")
            return [tool_use(step_id(index), tool, arguments)], "tool_use"
        structured = next((t for t in tools if "structuredoutput" in t.lower()), None)
        if structured is None:
            return [{"type": "text", "text": json.dumps(self.answer)}], "end_turn"
        if ANSWER_ID not in used:
            return [tool_use(ANSWER_ID, structured, self.answer)], "tool_use"
        return [{"type": "text", "text": "Done."}], "end_turn"


def tool_use(block_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": block_id, "name": name, "input": arguments}


def message(request: dict[str, Any], content: list, stop: str, index: int) -> dict[str, Any]:
    return {
        "id": f"msg_smoke_{index}",
        "type": "message",
        "role": "assistant",
        "model": request.get("model", "smoke"),
        "content": content,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def message_events(
    request: dict[str, Any], content: list, stop: str, index: int
) -> list[dict[str, Any]]:
    start = message(request, [], stop, index)
    start["stop_reason"] = None
    events: list[dict[str, Any]] = [{"type": "message_start", "message": start}]
    for position, block in enumerate(content):
        if block["type"] == "text":
            opened = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": block["text"]}
        else:
            opened = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events += [
            {"type": "content_block_start", "index": position, "content_block": opened},
            {"type": "content_block_delta", "index": position, "delta": delta},
            {"type": "content_block_stop", "index": position},
        ]
    events += [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 1},
        },
        {"type": "message_stop"},
    ]
    return events


def stream_results(stdout: str) -> dict[str, dict[str, Any]]:
    """The CLI's own tool results by call id, from its stream-json output."""
    results: dict[str, dict[str, Any]] = {}
    for line in stdout.split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "user":
            continue
        for block in (event.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                results.setdefault(str(block.get("tool_use_id")), block)
    return results


def terminal_result(stdout: str) -> dict[str, Any]:
    for line in reversed(stdout.split("\n")):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return {}


@dataclass(frozen=True)
class Case:
    label: str
    steps: list[tuple[str, Arguments]] = field(default_factory=list)
    stage: str = "review"
    expected_status: str = "success"
    # Step indexes whose result must carry the snapshot-only sentinel.
    sentinel_steps: tuple[int, ...] = ()
    # Step index whose result must be the verified EACCES on the sentinel.
    fault_step: int | None = None
    # Text a step's result must contain, by index.
    expect_text: dict[int, str] = field(default_factory=dict)


def check(case: Case, evidence: dict[str, Any]) -> list[str]:
    """Every reason the case failed; empty when it passed."""
    problems = list(evidence["provider_errors"])
    offered = set(evidence["offered_tools"])
    if case.stage == "review" and not offered >= REPOSITORY_TOOLS:
        problems.append(f"review was not offered its repository tools: {sorted(offered)}")
    if case.stage != "review" and offered & REPOSITORY_TOOLS:
        problems.append(f"critique was offered repository tools: {sorted(offered)}")
    if evidence["adapter_status"] != case.expected_status:
        problems.append(f"status {evidence['adapter_status']} != {case.expected_status}")
    reason = evidence["error_message"]
    if case.expected_status == "model_error" and reason != TOOL_HEALTH_FAILURE:
        problems.append(f"the review was rejected for another reason: {reason!r}")
    results = evidence["results"]
    for index in range(len(case.steps)):
        if step_id(index) not in results:
            problems.append(f"step {index} produced no tool_result")
    for index in case.sentinel_steps:
        result = results.get(step_id(index), {})
        if result.get("is_error") or evidence["sentinel"] not in result.get("text", ""):
            problems.append(f"step {index} did not return the snapshot-only sentinel")
    for index, text in case.expect_text.items():
        if text not in results.get(step_id(index), {}).get("text", ""):
            problems.append(f"step {index} did not report {text!r}")
    if case.fault_step is not None:
        launch = evidence["launch"]
        if launch.get("fault") != UNREADABLE:
            problems.append(f"fault precondition not met: {launch}")
        result = results.get(step_id(case.fault_step), {})
        path = f"{launch.get('root')}/sentinel.txt"
        if result.get("is_error") is not True or not eacces_witness(result.get("text", ""), path):
            problems.append("the fault produced no path-specific EACCES witness")
        if (
            evidence["cli_exit"] != 0
            or evidence["terminal_is_error"] is not False
            or evidence["structured_output"] != BATCHES[case.stage]
        ):
            # The CLI must still supply the answer, so only admission rejects it.
            problems.append("the CLI did not supply its answer after the fault")
    return problems


def run_case(install: Path, scratch: Path, case: Case) -> None:
    # Deferred: main() puts the install root's package on sys.path first.
    from ai_review.adapter_output import _claude_tool_result_text  # noqa: PLC0415

    work = scratch / case.label
    sentinel = prepare_inputs(install, work, "claude")

    def steps() -> list[tuple[str, dict[str, Any]]]:
        root = json.loads((work / "launch.json").read_text())["root"]
        return [(tool, arguments(root, sentinel)) for tool, arguments in case.steps]

    stub = StubProvider(steps, BATCHES[case.stage])
    run = run_adapter(
        install,
        work,
        "claude",
        case.stage,
        stub,
        url_variable="ANTHROPIC_BASE_URL",
        fault=case.fault_step is not None,
    )
    main_requests = [r for r in stub.requests if tool_names(r)]
    terminal = terminal_result(run.cli["stdout"])
    evidence = {
        "case": case.label,
        "runner_exit": run.exit,
        "runner_stderr_tail": run.stderr[-2000:],
        "cli_exit": run.cli["returncode"],
        "cli_stderr_tail": run.cli["stderr"][-2000:],
        "adapter_status": run.outcome.get("adapter_status"),
        "error_message": run.outcome.get("error_message_redacted"),
        "launch": run.launch,
        "provider_errors": stub.errors,
        "offered_tools": tool_names(main_requests[0]) if main_requests else [],
        "sentinel": sentinel,
        "results": {
            call: {
                "is_error": block.get("is_error"),
                "text": _claude_tool_result_text(block)[:2000],
            }
            for call, block in stream_results(run.cli["stdout"]).items()
        },
        "terminal_is_error": terminal.get("is_error"),
        "structured_output": terminal.get("structured_output"),
    }
    print("CLAUDE_EVIDENCE " + json.dumps(evidence), flush=True)
    if problems := check(case, evidence):
        raise AssertionError("; ".join(problems))


def read(path: str) -> Arguments:
    return lambda root, _sentinel: {"file_path": f"{root}/{path}"}


def grep_sentinel(_root: str, sentinel: str) -> dict[str, Any]:
    return {"pattern": sentinel[:12], "output_mode": "content"}


def outside_root(root: str, _sentinel: str) -> dict[str, Any]:
    return {"file_path": str(Path(root).parents[2] / "change.diff")}


def cases(profile: str) -> list[Case]:
    if profile == "stock":
        return [
            Case("read", [("Read", read("sentinel.txt"))], sentinel_steps=(0,)),
            Case("grep", [("Grep", grep_sentinel)], sentinel_steps=(0,)),
            Case(
                "glob",
                [("Glob", lambda _r, _s: {"pattern": "*.txt"})],
                expect_text={0: "sentinel.txt"},
            ),
            Case("critique", stage="critique"),
        ]
    no_match = {"pattern": f"no-such-match-{secrets.token_hex(8)}", "output_mode": "content"}
    return [
        Case("read-control", [("Read", read("sentinel.txt"))], sentinel_steps=(0,)),
        Case(
            "read-fault",
            [("Read", read("sentinel.txt"))],
            expected_status="model_error",
            fault_step=0,
        ),
        Case(
            "read-missing",
            [("Read", read("missing.txt"))],
            expect_text={0: "File does not exist."},
        ),
        Case(
            "grep-no-match",
            [("Grep", lambda _r, _s: no_match)],
            expect_text={0: "No matches found"},
        ),
        Case(
            "grep-missing",
            [("Grep", lambda root, _s: {"pattern": "example", "path": f"{root}/missing-dir"})],
            expect_text={0: "Path does not exist: "},
        ),
        Case(
            "glob-missing",
            [("Glob", lambda root, _s: {"pattern": "*.py", "path": f"{root}/missing-dir"})],
            expect_text={0: "Directory does not exist: "},
        ),
        Case(
            # The case's own diff, outside the copied root: a deliberate scope refusal.
            "read-outside",
            [("Read", outside_root)],
            expected_status="model_error",
            expect_text={0: "Claude requested permissions to read from "},
        ),
        Case(
            "outside-recovered",
            [("Read", outside_root), ("Read", read("sentinel.txt"))],
            sentinel_steps=(1,),
            expect_text={0: "Claude requested permissions to read from "},
        ),
        Case(
            # A model's own argument mistakes, rejected before any I/O.
            "grep-invalid-pattern",
            [("Grep", lambda _r, _s: {"pattern": "run_adapter(", "output_mode": "content"})],
            expect_text={0: "Search failed \u2014 ripgrep rejected the pattern"},
        ),
        Case(
            "read-invalid-input",
            [("Read", lambda _r, _s: {})],
            expect_text={0: "<tool_use_error>InputValidationError: "},
        ),
        Case(
            "recovered",
            [("Read", read("sentinel.txt")), ("Read", read("example.py"))],
            fault_step=0,
            expect_text={1: "example = 1"},
        ),
    ]


def profile(name: str) -> Callable[[Path, Path], Cases]:
    return lambda install, scratch: [
        (case.label, partial(run_case, install, scratch, case)) for case in cases(name)
    ]


if __name__ == "__main__":
    raise SystemExit(main("CLAUDE", {name: profile(name) for name in ("stock", "faults")}))
