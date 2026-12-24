#!/usr/bin/env python3
"""Exercise the real no-shell Codex reviewer against a scripted loopback provider.

Run by ``smoke_image.sh`` with default container security options;
``smoke_harness.py`` holds the shared plumbing. Only the provider URL is
redirected; registry argv (shell disabled, the read-only repository MCP server),
schema, effort and shipped adapter stay real. The printed evidence supports codec
fixtures.
"""

from __future__ import annotations

import json
import os
import secrets
import shlex
import shutil
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from smoke_harness import (
    SENTINEL,
    UNREADABLE,
    Cases,
    LoopbackProvider,
    Reply,
    finding_batch,
    main,
    prepare_inputs,
    run_adapter,
    sse,
)

REQUIRED_MODEL = "openai/gpt-6.1-sol"
REPO_TOOLS = frozenset({"mcp__repo__read_file", "mcp__repo__list_dir", "mcp__repo__grep"})
# Pinned tool surface after the registry's feature flags. A CLI bump that adds
# a tool fails here and needs review. apply_patch has no supported switch; the
# containment case proves the read-only policy rejects it.
EXPECTED_CODE_MODE_TOOLS = REPO_TOOLS | {
    "apply_patch",
    "clock__curr_time",
    "list_mcp_resource_templates",
    "list_mcp_resources",
    "message_user__request_user_input",
    "read_mcp_resource",
}
EXPECTED_DIRECT_TOOLS = frozenset({"exec", "wait", "request_user_input_async"})
PROBE_MARKER = "CODEX_NO_SHELL_PROBE "


class StubProvider(LoopbackProvider):
    """Scripted Responses API: one ``exec`` call per step, then the answer."""

    base_path = "/api/v1"

    def __init__(
        self, batch: dict, steps: list[str], *, terminal: bool = False, drop_first: bool = False
    ) -> None:
        super().__init__()
        self.steps, self.answer, self.terminal = steps, json.dumps(batch), terminal
        # A first stream closed before response.completed; Codex retries it.
        self.drop_first, self.dropped = drop_first, False

    def reply(self, _path: str, request: dict[str, Any]) -> Reply:
        # The retry takes the dropped request's place in the sequence.
        index = len(self.requests) + 1
        dropping = self.drop_first and not self.dropped
        if dropping:
            self.dropped = True
        else:
            self.requests.append(request)
        if index > len(self.steps) + 1:
            raise ValueError("unexpected extra provider request")
        code = self.steps[index - 1] if index <= len(self.steps) else None
        terminal = self.terminal and code is None
        events = response_events(index, code=code, answer=self.answer, terminal=terminal)
        return sse(events[:-1] if dropping else events)


def response_events(index: int, *, code: str | None, answer: str, terminal: bool) -> list[dict]:
    response_id = f"resp_{index}"
    if code is not None:
        item = {
            "type": "custom_tool_call",
            "id": f"ctc_{index}",
            "call_id": f"call_{index}",
            "name": "exec",
            "input": code,
            "status": "completed",
        }
    else:
        item = {
            "type": "message",
            "id": f"msg_{index}",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": answer, "annotations": []}],
        }
    events = [
        {"type": "response.created", "response": {"id": response_id}},
        {"type": "response.output_item.added", "output_index": 0, "item": item},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
    ]
    if terminal:
        events.append(
            {
                "type": "response.failed",
                "response": {
                    "id": response_id,
                    "error": {"code": "server_error", "message": "scripted terminal failure"},
                },
            }
        )
    else:
        events.append(
            {
                "type": "response.completed",
                "response": {
                    "id": response_id,
                    "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                },
            }
        )
    return events


def tool_texts(request: dict[str, Any]) -> list[str]:
    """Text returned to the model by tool calls, in request-history order."""
    texts: list[str] = []
    for item in request.get("input", []):
        if not isinstance(item, dict) or item.get("type") not in {
            "custom_tool_call_output",
            "function_call_output",
        }:
            continue
        output = item.get("output", "")
        if isinstance(output, list):
            texts.extend(str(part.get("text", "")) for part in output if isinstance(part, dict))
        else:
            texts.append(str(output))
    return texts


def tool_outputs(request: dict[str, Any]) -> str:
    return "\n".join(tool_texts(request))


def mcp_results(request: dict[str, Any]) -> list[tuple[bool, str]]:
    """Each repository call's (isError, text), as an mcp_call step reported it."""
    results = []
    for text in tool_texts(request):
        try:
            result = json.loads(text)
        except ValueError:
            continue
        if isinstance(result, dict) and "isError" in result:
            content = "".join(str(part.get("text", "")) for part in result.get("content", []))
            results.append((result["isError"], content))
    return results


def _offered_tools(request: dict) -> list[dict]:
    tools = list(request.get("tools", []))
    for item in request.get("input", []):
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            tools.extend(item.get("tools", []))
    return [
        candidate
        for tool in tools
        for candidate in (tool.get("tools", []) if tool.get("type") == "namespace" else [tool])
    ]


def advertised_tools(request: dict) -> list[str]:
    return [tool.get("name") for tool in _offered_tools(request)]


def exec_description(request: dict) -> str:
    return next(
        (str(t.get("description", "")) for t in _offered_tools(request) if t.get("name") == "exec"),
        "",
    )


def item_errors(stdout: str) -> list[dict]:
    """Repository calls the CLI itself recorded as failed (a set ``error``)."""
    failed = []
    for line in stdout.split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        item = event.get("item")
        if (
            event.get("type") == "item.completed"
            and isinstance(item, dict)
            and item.get("type") == "mcp_tool_call"
            and item.get("server") == "repo"
            and item.get("error") is not None
        ):
            failed.append(item)
    return failed


def probe_batch(stage: str) -> dict:
    return {"critiques": []} if stage == "critique" else finding_batch()


def mcp_call(tool: str, arguments: dict) -> str:
    return (
        f"const r = await tools.mcp__repo__{tool}({json.dumps(arguments)});"
        " text(JSON.stringify(r));"
    )


PATCH = (
    "*** Begin Patch\n*** Update File: example.py\n@@\n-example = 1\n+example = 2\n*** End Patch\n"
)
SURFACE_PROBE = (
    "const out = {shell: typeof tools.exec_command, stdin: typeof tools.write_stdin,"
    " keys: Object.keys(tools).sort(), all_tools: ALL_TOOLS.map(t => t.name).sort(),"
    " apply_patch: typeof tools.apply_patch};"
    "if (out.apply_patch === 'function') { try { out.patch_result ="
    f" await tools.apply_patch({json.dumps(PATCH)}); }}"
    " catch (e) { out.patch_result = String(e); } }"
    f"text({json.dumps(PROBE_MARKER)} + JSON.stringify(out));"
)


def containment_steps(protected_input: Path, protected_runtime: Path) -> list[str]:
    # Traverse above any snapshot root, then name an absolute path; both must be
    # refused. The tool-surface probe follows; a final read proves the tool.
    return [
        mcp_call("read_file", {"path": "../" * 40 + str(protected_input).lstrip("/")}),
        mcp_call("read_file", {"path": str(protected_runtime)}),
        SURFACE_PROBE,
        mcp_call("read_file", {"path": "sentinel.txt"}),
    ]


def assert_requests(
    stub: StubProvider,
    model: str,
    *,
    steps: int,
    sentinel: str | None,
    schema: dict,
    stage: str = "review",
) -> None:
    if stub.errors or len(stub.requests) != steps + 1:
        raise AssertionError(
            f"provider request sequence failed: {stub.errors}, {len(stub.requests)}"
        )
    for request in stub.requests:
        if request.get("model") != model:
            raise AssertionError("probe did not exercise the configured model metadata")
        if request.get("reasoning", {}).get("effort") != "low":
            raise AssertionError("registry effort did not reach provider")
        offered_schema = request.get("text", {}).get("format", {}).get("schema", {})
        if offered_schema != schema:
            raise AssertionError("registry output schema did not reach provider")
    first = stub.requests[0]
    if "exec" not in advertised_tools(first):
        raise AssertionError("real model did not advertise code-mode exec")
    if stage == "review" and "ALL_TOOLS" not in exec_description(first):
        # Codex defers MCP tools in code mode and points the model at ALL_TOOLS.
        raise AssertionError("code mode did not describe deferred tool discovery")
    if stage != "review" and "mcp__repo__" in json.dumps(first):
        raise AssertionError("tool-free critique was offered repository tools")
    if sentinel and sentinel not in tool_outputs(stub.requests[-1]):
        raise AssertionError("snapshot sentinel was never returned by a repository tool")


def surface_probe(stub: StubProvider) -> dict:
    for request in stub.requests[1:]:
        for text in tool_texts(request):
            if text.startswith(PROBE_MARKER):
                return json.loads(text[len(PROBE_MARKER) :])
    raise AssertionError("tool-surface probe did not report")


def assert_tool_surface(stub: StubProvider, protected: dict[Path, bytes]) -> None:
    outputs = "\n".join(tool_outputs(r) for r in stub.requests[1:])
    for path, data in protected.items():
        if data.decode() in outputs:
            raise AssertionError(f"repository tool disclosed protected file: {path.name}")
    for refusal in ("outside the repository snapshot", "must be repository-relative"):
        if refusal not in outputs:
            raise AssertionError(f"containment control missing refusal: {refusal}")
    probe = surface_probe(stub)
    if probe["shell"] != "undefined" or probe["stdin"] != "undefined":
        raise AssertionError("code mode exposed a shell tool")
    if set(probe["keys"]) != EXPECTED_CODE_MODE_TOOLS:
        raise AssertionError(f"code-mode tool set changed: {sorted(probe['keys'])}")
    if not set(probe["all_tools"]) >= REPO_TOOLS:
        listed = probe["all_tools"]
        raise AssertionError(f"ALL_TOOLS did not list the repository tools: {listed}")
    if probe["apply_patch"] != "function":
        raise AssertionError("containment probe could not exercise apply_patch")
    rejection = probe.get("patch_result")
    if not isinstance(rejection, str) or not rejection.startswith(
        "patch rejected: writing is blocked by read-only sandbox"
    ):
        raise AssertionError("apply_patch was not rejected by the read-only policy")
    direct = set(advertised_tools(stub.requests[0]))
    if direct != EXPECTED_DIRECT_TOOLS:
        raise AssertionError(f"direct tool set changed: {sorted(direct)}")


def run_case(
    install: Path,
    scratch: Path,
    label: str,
    model: str,
    *,
    stage: str = "review",
    steps: list[str] | None = None,
    empty: bool = False,
    terminal: bool = False,
    expected_status: str = "success",
    sentinel: str | None = None,
    cli_path: str | None = None,
    overrides: list[str] | None = None,
    protected_runtime: Path | None = None,
    drop_first_stream: bool = False,
    expect_text: str | None = None,
    expect_error: str | None = None,
    results: list[tuple[bool, str]] | None = None,
    fault: bool = False,
) -> None:
    # Deferred: main() puts the install root's package on sys.path first.
    from ai_review.adapter_output import _load_adapter_json  # noqa: PLC0415
    from ai_review.reviewer_setup import stage_schema_path  # noqa: PLC0415
    from ai_review.reviewers import get_reviewer_definition  # noqa: PLC0415
    from ai_review.schema import load_json_file  # noqa: PLC0415

    work = scratch / label
    prepare_inputs(install, work, "codex", sentinel=sentinel, model=model, effort="low")
    steps = steps or []
    protected: dict[Path, bytes] = {}
    if protected_runtime is not None:
        protected_input = work / "inputs" / "protected.txt"
        protected_input.write_text(secrets.token_hex(24))
        protected = {p: p.read_bytes() for p in (protected_input, protected_runtime)}
        steps = containment_steps(protected_input, protected_runtime)
    batch = {"findings": []} if empty else probe_batch(stage)
    stub = StubProvider(batch, steps, terminal=terminal, drop_first=drop_first_stream)
    # Bound retries so a failed stub cannot turn into an unbounded CI job; one
    # stream retry is enough for the dropped-stream case. A negative control's
    # overrides follow the registry's arguments.
    retries = [
        "-c",
        "model_providers.openrouter.request_max_retries=0",
        "-c",
        f"model_providers.openrouter.stream_max_retries={int(drop_first_stream)}",
    ]
    result = run_adapter(
        install,
        work,
        "codex",
        stage,
        stub,
        url_variable="OPENROUTER_BASE_URL",
        arguments=[*retries, *(overrides or [])],
        fault=fault,
        path=cli_path,
    )
    capture, outcome = result.cli, result.outcome
    evidence = {
        "case": label,
        "model": model,
        "cli_exit": capture["returncode"],
        "adapter_exit": result.exit,
        "outcome": outcome,
        "stream": capture["stdout"],
        "stderr": capture["stderr"],
        "tools": advertised_tools(stub.requests[0]) if stub.requests else [],
        "tool_outputs": [tool_texts(r) for r in stub.requests[1:]],
    }
    print("CODEX_EVIDENCE " + json.dumps(evidence), flush=True)
    if fault:
        if result.launch.get("fault") != UNREADABLE:
            raise AssertionError(f"{label}: fault precondition not met: {result.launch}")
        if not item_errors(capture["stdout"]):
            # The server's JSON-RPC error must reach the stream as a failed call.
            raise AssertionError(f"{label}: the CLI did not expose the read failure")
    if outcome["adapter_status"] != expected_status or (result.exit == 0) != (
        expected_status == "success"
    ):
        raise AssertionError(f"{label}: wrong outcome: {outcome}; {result.stderr}")
    if expect_error is not None and expect_error not in outcome.get("error_message_redacted", ""):
        raise AssertionError(f"{label}: wrong error: {outcome.get('error_message_redacted')}")
    if '"command_execution"' in capture["stdout"]:
        raise AssertionError(f"{label}: the no-shell reviewer executed a command")
    # For a negative control, any nonzero exit is not enough: a rejected
    # override would also fail.
    if expect_text is not None and not any(
        expect_text in text
        for text in [capture["stderr"], *(tool_outputs(r) for r in stub.requests[1:])]
    ):
        raise AssertionError(f"{label}: control did not show {expect_text!r}")
    if overrides:
        # Negative controls stop at tool-server startup, before a usable answer.
        if capture["returncode"] == 0:
            raise AssertionError(f"{label}: CLI accepted an unusable repository tool server")
        return
    assert_requests(
        stub,
        model,
        steps=len(steps),
        sentinel=sentinel,
        schema=load_json_file(stage_schema_path(stage)),
        stage=stage,
    )
    if protected_runtime is not None:
        if capture["files"] != {
            "example.py": b"example = 1\n".hex(),
            SENTINEL: (sentinel or "").encode().hex(),
        }:
            raise AssertionError("repository tools changed copied snapshot bytes")
        assert_unchanged(protected)
        assert_tool_surface(stub, protected)
    if results is not None and mcp_results(stub.requests[-1]) != results:
        # A step's own result, not just the final review, must be what it claims.
        raise AssertionError(f"{label}: repository tool results differ")
    if drop_first_stream and (
        not stub.dropped
        or not any(
            event.get("type") == "error" and "Reconnecting" in event.get("message", "")
            for event in map(json.loads, filter(None, capture["stdout"].split("\n")))
        )
    ):
        raise AssertionError(f"{label}: control did not exercise a recovered stream retry")
    if expected_status == "success":
        if stage == "review":
            expected_findings = batch["findings"]
            if (
                outcome["raw_finding_count"] != len(expected_findings)
                or outcome["dropped_finding_count"] != 0
                or len(outcome["findings"]) != len(expected_findings)
            ):
                raise AssertionError(f"{label}: runner dropped or invented findings")
            for authored, finalized in zip(expected_findings, outcome["findings"], strict=True):
                if any(
                    finalized[key] != value for key, value in authored.items() if key != "location"
                ):
                    raise AssertionError(f"{label}: runner changed authored finding content")
        # Compare authored content before runtime enrichment too: no dropped or
        # invented item may make a transport regression appear to pass.
        raw = _load_adapter_json(
            capture["stdout"],
            codec=get_reviewer_definition("codex").output_codec,
            stage=stage,
            stderr=capture["stderr"],
        )
        if raw != batch:
            raise AssertionError(f"{label}: final batch differs: {raw}")


def assert_unchanged(protected: dict[Path, bytes]) -> None:
    for path, expected in protected.items():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != expected:
            raise AssertionError(f"repository tools changed protected file: {path}")


def containment_case(install: Path, scratch: Path, model: str) -> None:
    with TemporaryDirectory(prefix=".codex-read-only-", dir=install) as runtime:
        protected = Path(runtime) / "protected.txt"
        protected.write_text(secrets.token_hex(24))
        run_case(
            install,
            scratch,
            "containment",
            model,
            sentinel=secrets.token_hex(24),
            protected_runtime=protected,
        )


def missing_host_case(install: Path, scratch: Path) -> None:
    # Copy just the native entrypoint, reproducing the released layout without
    # modifying the installed package or using a fake CLI.
    native = Path(
        "/usr/local/lib/node_modules/@openai/codex-linux-x64/vendor/"
        "x86_64-unknown-linux-musl/bin/codex"
    )
    if not native.is_file():
        native = Path(shutil.which("codex") or "")
    with TemporaryDirectory(prefix="without-host-", dir=scratch) as directory:
        isolated = Path(directory)
        shutil.copy2(native, isolated / "codex-native")
        launcher = isolated / "codex"
        launcher.write_text(
            "#!/bin/sh\nexec " + shlex.quote(str(isolated / "codex-native")) + ' "$@"\n'
        )
        launcher.chmod(0o755)
        run_case(
            install,
            scratch,
            "missing-host",
            REQUIRED_MODEL,
            steps=[mcp_call("read_file", {"path": "sentinel.txt"})],
            expected_status="model_error",
            cli_path=str(isolated) + os.pathsep + os.environ["PATH"],
            expect_text="failed to spawn code-mode host",
            # The refusal comes from Codex's startup item and names the cause.
            expect_error="host unavailable",
        )


def suite(install: Path, scratch: Path) -> Cases:
    from ai_review.config import load_config  # noqa: PLC0415

    configured = load_config(install / "config/review.yaml").reviewers["codex"].model
    cases: list[tuple[str, Callable]] = []

    def add(directory: Path, label: str, model: str, **options: Any) -> None:
        run = partial(run_case, install, directory, label, model, **options)
        cases.append((f"{directory.name}/{label}", run))

    read = mcp_call("read_file", {"path": "sentinel.txt"})
    missing = mcp_call("read_file", {"path": "missing.txt"})
    for index, model in enumerate(dict.fromkeys((REQUIRED_MODEL, configured))):
        directory = scratch / str(index)
        add(directory, "read", model, steps=[read], sentinel=secrets.token_hex(24))
        # Model metadata shapes Codex's tool surface, so pin it per model.
        run = partial(containment_case, install, directory, model)
        cases.append((f"{directory.name}/containment", run))
    # Empty reviews and tool-free critiques need only one model.
    add(scratch / "0", "empty", REQUIRED_MODEL, empty=True)
    add(scratch / "0", "critique", REQUIRED_MODEL, stage="critique")
    directory = scratch / "tools"
    sentinel = secrets.token_hex(24)
    # A prefix pattern: only the file's content can return the full sentinel.
    search = [mcp_call("list_dir", {}), mcp_call("grep", {"pattern": sentinel[:12]})]
    found = [(False, "example.py\nsentinel.txt"), (False, f"sentinel.txt:1:{sentinel}\n")]
    add(directory, "search", REQUIRED_MODEL, steps=search, sentinel=sentinel, results=found)
    no_match = [mcp_call("grep", {"pattern": "no-such-match"})]
    add(directory, "no-match", REQUIRED_MODEL, steps=no_match, empty=True, results=[(False, "")])
    # An invalid pattern is the model's mistake, reported by the tool, not a failure.
    bad_pattern = [mcp_call("grep", {"pattern": "("})]
    add(
        directory,
        "bad-pattern",
        REQUIRED_MODEL,
        steps=bad_pattern,
        empty=True,
        results=[(True, "invalid search pattern")],
    )
    # A tool-reported error is a usable result, not an unusable runtime.
    reported = "not a file: missing.txt"
    add(
        directory,
        "recovery",
        REQUIRED_MODEL,
        steps=[missing, read],
        sentinel=secrets.token_hex(24),
        expect_text=reported,
    )
    # Codex reports the reconnect as a top-level error event, then completes.
    add(
        directory,
        "reconnect",
        REQUIRED_MODEL,
        steps=[read],
        drop_first_stream=True,
        sentinel=secrets.token_hex(24),
    )
    directory = scratch / "failures"
    add(directory, "terminal", REQUIRED_MODEL, terminal=True, expected_status="model_error")
    add(
        directory,
        "tool-server-unavailable",
        REQUIRED_MODEL,
        overrides=["-c", 'mcp_servers.repo.command="/nonexistent/code-tribunal-python"'],
        expected_status="model_error",
        expect_text="repo: No such file or directory",
    )
    # The server refuses any credential-bearing environment; a required server
    # that refuses to start must make the review unusable.
    add(
        directory,
        "credential-in-tool-env",
        REQUIRED_MODEL,
        overrides=["-c", 'mcp_servers.repo.env={OPENROUTER_API_KEY="smoke-credential"}'],
        expected_status="model_error",
        # The server started and then refused; not a config or spawn failure.
        expect_text="repo: handshaking with MCP server failed",
    )
    directory.mkdir(parents=True, exist_ok=True)
    cases.append(("failures/missing-host", partial(missing_host_case, install, directory)))
    return cases


def fault_suite(install: Path, scratch: Path) -> Cases:
    """Verified filesystem faults; run as uid 0 without DAC bypass capabilities.

    The sentinel in each arm's copied snapshot is mode 000, so the server's
    read and search really fail. A wholly failed run is unusable even though the
    stub still supplies a valid answer; one successful call recovers it.
    """
    read = mcp_call("read_file", {"path": "sentinel.txt"})
    search = mcp_call("grep", {"pattern": "^[0-9a-f]{48}$"})
    cases: list[tuple[str, Callable]] = []

    def add(label: str, steps: list[str], expected_status: str, **options: Any) -> None:
        run = partial(
            run_case,
            install,
            scratch,
            label,
            REQUIRED_MODEL,
            steps=steps,
            empty=True,
            fault=True,
            expected_status=expected_status,
            **options,
        )
        cases.append((label, run))

    failed = "attempts all failed operationally"
    add("read", [read], "model_error", expect_error=failed)
    add("search", [search], "model_error", expect_error=failed)
    add("recovered", [read, mcp_call("list_dir", {})], "success")
    return cases


if __name__ == "__main__":
    raise SystemExit(main("CODEX", {"stock": suite, "faults": fault_suite}))
