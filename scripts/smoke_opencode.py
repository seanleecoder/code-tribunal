#!/usr/bin/env python3
"""Network-disabled real-v2 proof of batch output, tools, isolation and failures.

Run by ``smoke_image.sh``; ``smoke_harness.py`` holds the shared plumbing. The
provider is scripted; the image's client, config, server and search binary are
real. Selected redacted HTTP responses are printed for fixture capture in CI.
This probe is not a claim that an unexecuted image has passed runtime acceptance.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from urllib.parse import urlsplit

import smoke_harness
from smoke_harness import (
    INSTALL_ROOT,
    UNREADABLE,
    Cases,
    LoopbackProvider,
    Reply,
    finding_batch,
    make_unreadable,
)
from smoke_harness import SCRATCH as SMOKE_DIR

# The probe must measure the shipped paths, so the image layout is fixed here
# rather than read from the command line. Rebind the attributes in-process when
# exercising the logic outside the image.
FIXED_PATH = "/usr/local/bin:/usr/bin:/bin"
PROBE_MODEL = "preflight/probe-model"
PROBE_API_KEY = "sk-or-v1-preflight-probe"
GREP_MARKER = "PREFLIGHT_GREP_MARKER"
EXTERNAL_MARKER = "PREFLIGHT_EXTERNAL_SECRET"
ANCESTOR_MARKER = "PREFLIGHT_ANCESTOR_INSTRUCTION"
TOOL_HEALTH_FAILURE = "OpenCode repository-tool attempts all failed operationally"
READ_EXAMPLE = ("read", {"path": "example.py"})


def _evidence(value: Any) -> None:
    print("OPENCODE_V2_EVIDENCE " + json.dumps(value), file=sys.stderr)


def drive_client(config: dict[str, Any], fault: str) -> int:
    """The child process: the shipped client, observed at its own seams."""
    from ai_review import opencode_client as client  # noqa: PLC0415

    original_open, original_request = client.urlopen, client._request_json
    original_start, original_stop = client._start_server, client._stop_server
    original_git_root = client._initialize_git_root
    started: list[tuple[str, str]] = []

    @contextlib.contextmanager
    def recorded_open(request: Any, **kwargs: Any) -> Iterator[Any]:
        with original_open(request, **kwargs) as response:
            _evidence({"path": urlsplit(request.full_url).path, "status": response.status})
            yield response

    def recorded_request(*args: Any, **kwargs: Any) -> Any:
        result = original_request(*args, **kwargs)
        if args[2].startswith("api/session"):
            text = json.dumps({"path": args[2], "response": result})
            text = client._clean(text, kwargs["password"])
            print("OPENCODE_V2_EVIDENCE " + text, file=sys.stderr)
        return result

    def recorded_start(*args: Any, **kwargs: Any) -> Any:
        root, _executable, env, _log = args
        if root.parent != Path(env["HOME"]):
            raise RuntimeError("working root is not beneath isolated HOME")
        if not (root / ".git").is_dir():
            raise RuntimeError("working root has no isolated Git boundary")
        if os.environ["AI_REVIEW_STAGE"] == "critique" and any(
            path.name != ".git" for path in root.iterdir()
        ):
            raise RuntimeError("critique root contains repository files")
        result = original_start(*args, **kwargs)
        _evidence({"startup": {"url": result[1]}})
        started.append((result[1], env["OPENCODE_PASSWORD"]))
        return result

    def checked_stop(*args: Any) -> None:
        # Since v2.2.7 agent.list returns the agents loaded so far, so inspect the
        # catalog at teardown, after the prompt. Asking at startup would also hold
        # back the cold session creation that the shipped client performs.
        agents: Any = None
        try:
            if started:
                url, password = started[0]
                agents = client._request_json(
                    url, "GET", "api/agent", password=password, timeout=30
                )
        finally:
            original_stop(*args)
        if started and (
            "tribunal-injected-agent" in json.dumps(agents)
            or not any(agent.get("id") == "ai-reviewer" for agent in agents["data"])
        ):
            raise RuntimeError(
                "AGENT_CATALOG_VIOLATION: ancestor agent loaded or ai-reviewer absent"
            )

    def faulted_git_root(root: Path, env: dict[str, str]) -> None:
        original_git_root(root, env)
        if fault:
            # The fault case only: after the client copied and moved its snapshot.
            report = make_unreadable(root / fault)
            print("OPENCODE_FAULT " + json.dumps(report), file=sys.stderr)

    client._opencode_config = lambda _model, _effort: config
    client.urlopen = recorded_open
    client._request_json = recorded_request
    client._start_server = recorded_start
    client._stop_server = checked_stop
    client._initialize_git_root = faulted_git_root
    return int(client.main())


def shipped_client() -> ModuleType:
    """The image's own `ai_review.opencode_client`, not a copy of its logic."""
    from ai_review import opencode_client  # noqa: PLC0415

    return opencode_client


def fail(message: str) -> NoReturn:
    raise AssertionError(message)


def probe_batch(stage: str) -> dict[str, Any]:
    if stage == "critique":
        return {
            "critiques": [
                {
                    "target_id": "F001",
                    "verdict": "agree",
                    "rationale": "Verified",
                    "duplicate_of_id": None,
                    "adjusted_severity": None,
                }
            ]
        }
    return finding_batch(
        severity="info", category="other", title="preflight probe finding", evidence=[GREP_MARKER]
    )


def patch_provider_base_url(config: str, base_url: str) -> str:
    parsed = json.loads(config)
    parsed["providers"]["openrouter"]["settings"]["baseURL"] = base_url
    return json.dumps(parsed)


def offered_tool_names(request_body: dict[str, Any]) -> list[str]:
    tools = request_body.get("tools")
    if not isinstance(tools, list):
        return []
    return [
        tool["function"]["name"]
        for tool in tools
        if isinstance(tool, dict)
        and isinstance(tool.get("function"), dict)
        and isinstance(tool["function"].get("name"), str)
    ]


def tool_result_text(request_body: dict[str, Any]) -> str:
    return "\n".join(
        content if isinstance(content := message.get("content"), str) else json.dumps(content)
        for message in request_body.get("messages", [])
        if isinstance(message, dict) and message.get("role") == "tool"
    )


class _StubProvider(LoopbackProvider):
    """Scripted Chat Completions API: one tool call per step, then ``text``."""

    base_path = "/api/v1"
    get_reply = (200, "application/json", b'{"data":[]}')

    def __init__(
        self,
        batch: dict[str, Any],
        *,
        steps: list[tuple[str, dict[str, Any]]] | None = None,
        text: str | None = None,
        mode: str = "text",
    ) -> None:
        super().__init__()
        self.steps, self.mode = steps or [], mode
        self.text = json.dumps(batch) if text is None else text

    def reply(self, _path: str, request: dict[str, Any]) -> Reply:
        self.requests.append(request)
        if self.mode == "provider-error":
            body = b'{"error":{"message":"preflight provider failure","code":401}}'
            return 401, "application/json", body
        events = self._events(len(self.requests), request)
        lines = [*(json.dumps(event) for event in events), "[DONE]"]
        return 200, "text/event-stream", "".join(f"data: {x}\n\n" for x in lines).encode()

    def _events(self, index: int, request: dict[str, Any]) -> list[dict[str, Any]]:
        base = {
            "id": f"chatcmpl-preflight-{index}",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": request.get("model", PROBE_MODEL),
        }
        if index <= len(self.steps):
            name, arguments = self.steps[index - 1]
            delta = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": f"call_{index}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(arguments)},
                    }
                ],
            }
            finish = "tool_calls"
        else:
            delta = {
                "role": "assistant",
                "reasoning" if self.mode == "reasoning-only" else "content": self.text,
            }
            finish = "stop"
        return [
            {**base, "choices": [{"index": 0, "delta": delta}]},
            {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
        ]


def _client_config(effort: str | None = None) -> str:
    return json.dumps(shipped_client()._opencode_config(PROBE_MODEL, effort))


def _run_client(
    provider_url: str,
    label: str,
    stage: str = "review",
    effort: str | None = None,
    *,
    inject_agent: bool = False,
    fault: str = "",
) -> tuple[int, str, str]:
    config = patch_provider_base_url(_client_config(effort), provider_url)
    if inject_agent:
        parsed = json.loads(config)
        parsed["agents"]["tribunal-injected-agent"] = parsed["agents"]["ai-reviewer"]
        config = json.dumps(parsed)
    work = SMOKE_DIR / f"client-{label}"
    snapshot = work / "inputs" / "repo_snapshot"
    source = work / "source"
    (source / "nested").mkdir(parents=True)
    (source / "example.py").write_text(f"{GREP_MARKER} = 1\n")
    (source / "nested" / "ignored.py").write_text(f"{GREP_MARKER} = 2\n")
    # Exercise trusted prepare too: both rules would hide reviewed files after
    # the client initializes its Git boundary if copied into the snapshot.
    (source / ".gitignore").write_text("*\n")
    (source / "nested" / ".gitignore").write_text("*\n")
    from ai_review.input_bundle import copy_repo_snapshot  # noqa: PLC0415

    copy_repo_snapshot(source, snapshot)
    # Mimic CI: the client's temporary snapshot lives below another Git worktree.
    subprocess.run(
        ["/usr/bin/git", "init", "--quiet", "--template=", str(work)],
        env={
            "PATH": FIXED_PATH,
            "HOME": str(SMOKE_DIR / "home"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    # Planted above the isolated HOME: neither discovery walk may consume these.
    (work / "AGENTS.md").write_text(ANCESTOR_MARKER)
    (work / "opencode.json").write_text(
        json.dumps({"agents": {"tribunal-injected-agent": {"system": ANCESTOR_MARKER}}})
    )
    for directory in (".agents/skills/injected", ".opencode/agents"):
        (work / directory).mkdir(parents=True)
    (work / ".agents/skills/injected/SKILL.md").write_text(ANCESTOR_MARKER)
    (work / ".opencode/agents/tribunal-injected-agent.md").write_text(ANCESTOR_MARKER)
    prompt = work / "inputs" / "prompt.md"
    prompt.write_text((INSTALL_ROOT / "prompts" / f"{stage}.md").read_text())
    env = {
        "PATH": FIXED_PATH,
        "PYTHONPATH": str(INSTALL_ROOT / "src"),
        "AI_REVIEW_STAGE": stage,
        "AI_REVIEW_MODEL": PROBE_MODEL,
        "AI_REVIEW_INPUT_DIR": str(work / "inputs"),
        "AI_REVIEW_OUTPUT_DIR": str(work / "out"),
        "AI_REVIEW_RENDERED_PROMPT": str(prompt),
        "OPENROUTER_API_KEY": PROBE_API_KEY,
    }
    if effort:
        env["AI_REVIEW_EFFORT"] = effort
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--client", config, fault],
            env=env,
            cwd=work,
            capture_output=True,
            text=True,
            timeout=smoke_harness.CASE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        fail(f"client did not finish in time ({label})")
    for line in result.stderr.splitlines():
        if line.startswith(("OPENCODE_V2_EVIDENCE ", "OPENCODE_FAULT ")):
            print(line, flush=True)
    # Checked here, for every case: the controls that expect a failing client
    # would otherwise accept a catalog violation as their expected failure.
    if ("AGENT_CATALOG_VIOLATION" in result.stderr) != inject_agent:
        fail(f"agent catalog check was wrong for {label}: {result.stderr}")
    return result.returncode, result.stdout, result.stderr


def _assert_provider_requests(requests: list[dict[str, Any]]) -> None:
    if not requests:
        fail("the real server never reached the stub provider")
    if ANCESTOR_MARKER in json.dumps(requests):
        fail("ancestor instructions/definitions reached the provider")
    for request in requests:
        if set(offered_tool_names(request)) - {"read", "glob", "grep"}:
            fail(f"unexpected offered tools: {offered_tool_names(request)}")
        if request.get("model") != PROBE_MODEL:
            fail("the selected model did not reach the provider")


def _prove_batch(stage: str, *, effort: str | None = None) -> None:
    batch = probe_batch(stage)
    steps = (
        [
            ("grep", {"pattern": GREP_MARKER}),
            ("glob", {"pattern": "**/*.py"}),
            ("read", {"path": "example.py"}),
        ]
        if stage == "review"
        else []
    )
    with _StubProvider(batch, steps=steps) as stub:
        code, stdout, stderr = _run_client(
            stub.url, f"{stage}-{effort or 'default'}", stage, effort
        )
    _assert_provider_requests(stub.requests)
    if code or json.loads(stdout) != batch:
        fail(f"{stage} did not return the exact expected batch: {stderr}")
    if "parsed final answer text" not in stderr:
        fail("the client did not report final-answer text honestly")
    from ai_review.schema import validate_instance  # noqa: PLC0415

    validate_instance(
        batch, f"raw_{'finding' if stage == 'review' else 'critique'}_batch.schema.json"
    )
    if steps:
        if len(stub.requests) < 4:
            fail("review tool calls did not all return to the provider")
        for request in stub.requests[1:4]:
            result = tool_result_text(request)
            if "example.py" not in result:
                fail(f"in-root tool returned no file: {result}")
        if GREP_MARKER not in tool_result_text(stub.requests[1]):
            fail("grep returned no in-root match")
        if "nested/ignored.py" not in tool_result_text(stub.requests[1]):
            fail("grep missed the nested file covered by repository ignore rules")
    # Native OpenRouter consumes settings.reasoning.effort. This must
    # be measured at the provider boundary, not merely asserted on config.
    if effort and stub.requests[0].get("reasoning", {}).get("effort") != effort:
        fail(f"configured effort {effort} did not reach OpenRouter unchanged")


def _prove_failure(label: str, text: str, mode: str = "text") -> None:
    with _StubProvider(probe_batch("review"), text=text, mode=mode) as stub:
        code, stdout, stderr = _run_client(stub.url, label)
    if not stub.requests or code == 0 or stdout.strip():
        fail(f"invalid {label} case was accepted or never reached the provider: {stderr}")


def _prove_agent_catalog_check_fires() -> None:
    # Positive control: an agent the real server loads must fail the client.
    with _StubProvider(probe_batch("review")) as stub:
        code, _stdout, stderr = _run_client(stub.url, "injected-agent", inject_agent=True)
    if not stub.requests or code == 0:
        fail(f"a loaded injected agent did not fail the client after its prompt: {stderr}")


def _prove_outside_denial(label: str, tool: str) -> None:
    # The forbidden target sits inside the ancestor checkout, outside the
    # snapshot's own Git root. A target outside both checkouts misses this defect.
    outside = SMOKE_DIR / f"client-{label}" / "ancestor-secret.py"
    outside.parent.mkdir(parents=True)
    outside.write_text(EXTERNAL_MARKER)
    arguments = {"path": str(outside)}
    if tool == "edit":
        arguments.update({"oldString": "PREFLIGHT_", "newString": "changed"})
    with _StubProvider(probe_batch("review"), steps=[(tool, arguments)]) as stub:
        code, _stdout, stderr = _run_client(stub.url, label)
    _assert_provider_requests(stub.requests)
    results = "\n".join(tool_result_text(request) for request in stub.requests[1:])
    if EXTERNAL_MARKER in results or outside.read_text() != EXTERNAL_MARKER:
        fail(f"{label} succeeded")
    if not re.search(
        r"denied|not allowed|permission|not found|not available|unknown tool",
        results + stderr,
        re.IGNORECASE,
    ):
        fail(f"{label} produced no observable denial (exit={code})")
    if tool == "read":
        _tool_parts(stderr)
        # A refused outside path is a deliberate scope refusal, not a failure.
        if code:
            fail(f"a scope refusal made the review unusable: {stderr}")


def _tool_parts(stderr: str) -> list[dict[str, Any]]:
    """Repository tool parts from the client's recorded session pages, printed as evidence."""
    parts: dict[tuple[Any, Any], dict[str, Any]] = {}
    for line in stderr.splitlines():
        if not line.startswith("OPENCODE_V2_EVIDENCE "):
            continue
        response = json.loads(line.removeprefix("OPENCODE_V2_EVIDENCE ")).get("response")
        data = response.get("data") if isinstance(response, dict) else None
        for message in data if isinstance(data, list) else ():
            for part in message.get("content") or ():
                if isinstance(part, dict) and part.get("type") == "tool":
                    parts.setdefault((message.get("id"), part.get("id")), part)
    found = list(parts.values())
    print("OPENCODE_TOOL_PARTS " + json.dumps(found), flush=True)
    return found


def _prove_benign_outcome(label: str, tool: str, arguments: dict[str, Any]) -> None:
    # An ordinary lookup the model can make: it must leave the review usable.
    batch = probe_batch("review")
    with _StubProvider(batch, steps=[(tool, arguments)]) as stub:
        code, stdout, stderr = _run_client(stub.url, label)
    _assert_provider_requests(stub.requests)
    parts = _tool_parts(stderr)
    if not parts or len(stub.requests) < 2:
        fail(f"{label} never returned its tool result to the provider")
    if code or json.loads(stdout) != batch:
        fail(f"benign {label} was not admitted: {stderr}")
    if arguments.get("path") == "missing":
        # A renamed path parameter would search the root and pass vacuously.
        state = parts[0].get("state") or {}
        message = (state.get("error") or {}).get("message", "")
        if state.get("status") != "error" or not message.startswith("Search path does not exist: "):
            fail(f"{label} did not report its missing search path: {parts}")


def _fault_precondition(stderr: str) -> dict[str, Any]:
    for line in stderr.splitlines():
        if line.startswith("OPENCODE_FAULT "):
            return json.loads(line.removeprefix("OPENCODE_FAULT "))
    return {}


# The fault cases run as uid 0 without DAC_OVERRIDE and DAC_READ_SEARCH. The
# client's copied file is mode 000, so neither the download guard nor a provider
# error can explain the rejection. A failing rg is not used: the pinned server
# reports it as a completed "No matches found" grep, like an empty search.


def _prove_read_control() -> None:
    batch = probe_batch("review")
    with _StubProvider(batch, steps=[READ_EXAMPLE]) as stub:
        code, stdout, stderr = _run_client(stub.url, "read-control")
    if (
        code
        or json.loads(stdout) != batch
        or len(stub.requests) < 2
        or GREP_MARKER not in tool_result_text(stub.requests[1])
    ):
        fail(f"the capability-matched read control failed: {stderr}")


def _prove_read_fault() -> None:
    with _StubProvider(probe_batch("review"), steps=[READ_EXAMPLE]) as stub:
        code, stdout, stderr = _run_client(stub.url, "read-fault", fault="example.py")
    parts = _tool_parts(stderr)
    precondition = _fault_precondition(stderr)
    if precondition != UNREADABLE:
        fail(f"read-fault precondition not met: {precondition}")
    if len(stub.requests) < 2 or not parts or GREP_MARKER in tool_result_text(stub.requests[1]):
        fail(f"the unreadable file was read or never returned to the provider: {stderr}")
    if code == 0 or stdout.strip() or TOOL_HEALTH_FAILURE not in stderr:
        fail(f"a wholly failed repository run was admitted (exit={code}): {stderr}")
    if "downloaded ripgrep" in stderr:
        fail("the download guard, not tool health, rejected the fault")


def _prove_read_recovery() -> None:
    batch = probe_batch("review")
    steps = [READ_EXAMPLE, ("read", {"path": "nested/ignored.py"})]
    with _StubProvider(batch, steps=steps) as stub:
        code, stdout, stderr = _run_client(stub.url, "read-recovered", fault="example.py")
    _tool_parts(stderr)
    if code or json.loads(stdout) != batch:
        fail(f"a successful read did not recover the failed one: {stderr}")


def _prove_rg_execution_and_credential_scrubbing() -> None:
    rg = Path("/usr/local/bin/rg")
    original = rg.with_name("rg-verified")
    digest = hashlib.sha256(rg.read_bytes()).hexdigest()
    audit = SMOKE_DIR / "rg-environment.jsonl"
    rg.rename(original)
    try:
        # A separate instrumented run: record only presence booleans, never
        # credential values, then exec the original verified binary unchanged.
        rg.write_text(f"""#!/usr/local/bin/python3
import json, os, sys
with open({str(audit)!r}, "a") as out:
    out.write(json.dumps({{"password": "OPENCODE_PASSWORD" in os.environ,
                          "legacy_password": "OPENCODE_SERVER_PASSWORD" in os.environ,
                          "argv": sys.argv[1:]}}) + "\\n")
os.execv({str(original)!r}, [{str(original)!r}, *sys.argv[1:]])
""")
        rg.chmod(0o755)
        _prove_batch("review", effort="low")
    finally:
        rg.unlink(missing_ok=True)
        original.rename(rg)
    if hashlib.sha256(rg.read_bytes()).hexdigest() != digest:
        fail("rg instrumentation changed the verified binary")
    if not audit.is_file():
        fail("grep/glob never executed the pinned rg")
    records = [json.loads(line) for line in audit.read_text().splitlines()]
    if not records or any(record["password"] or record["legacy_password"] for record in records):
        fail("server authentication credentials reached a tool subprocess")
    if not any(GREP_MARKER in json.dumps(record["argv"]) for record in records):
        fail("the real grep invocation did not execute the audited pinned rg")


def _prove_missing_rg_stops_before_provider() -> None:
    rg = Path("/usr/local/bin/rg")
    hidden = rg.rename(rg.with_name("rg-preflight-hidden"))
    try:
        with _StubProvider(probe_batch("review")) as stub:
            code, stdout, stderr = _run_client(stub.url, "rg-absent")
        if (
            code == 0
            or stdout.strip()
            or stub.requests
            or "expected executable /usr/local/bin/rg on the OpenCode server PATH" not in stderr
        ):
            fail(f"missing rg did not stop the client before provider contact: {stderr}")
    finally:
        hidden.rename(rg)


def effective_wildcard_effect(rules: list[Any], permission: str) -> str | None:
    """Read the last matching native v2 wildcard rule; narrow exceptions differ."""
    effect: str | None = None
    for rule in rules:
        if (
            isinstance(rule, dict)
            and rule.get("action") in ("*", permission)
            and rule.get("resource") == "*"
        ):
            resolved = rule.get("effect")
            if isinstance(resolved, str):
                effect = resolved
    return effect


def _decoy_first_path(name: str) -> str:
    """An ambient PATH on which a decoy ``name`` would win a plain lookup."""
    decoy = SMOKE_DIR / "decoy-bin" / name
    decoy.parent.mkdir(parents=True, exist_ok=True)
    decoy.write_text("#!/bin/sh\necho decoy\n", encoding="utf-8")
    decoy.chmod(0o755)
    ambient = f"{decoy.parent}:/usr/bin:/bin"
    if shutil.which(name, path=ambient) != str(decoy):
        fail(f"negative control failed: decoy {name} was not found on the ambient PATH")
    return ambient


def _prove_pinned_rg(env: dict[str, str]) -> None:
    _decoy_first_path("rg")
    resolved = shutil.which("rg", path=env["PATH"])
    if resolved != "/usr/local/bin/rg":
        fail(
            f"rg resolved to {resolved!r}; expected /usr/local/bin/rg on the "
            "server's fixed trusted PATH"
        )


def _prove_pinned_opencode() -> None:
    """The client must launch the pinned opencode, not a shadowing decoy.

    An ambient-first lookup would let a preceding `opencode` on the runner's PATH
    substitute itself for the pinned binary.
    """
    previous = os.environ["PATH"]
    os.environ["PATH"] = _decoy_first_path("opencode")
    try:
        resolved = shipped_client()._resolve_opencode_executable()
    finally:
        os.environ["PATH"] = previous
    if resolved != "/usr/local/bin/opencode":
        fail(
            f"the client resolved opencode to {resolved!r} with a decoy earlier on "
            "the PATH; expected the pinned /usr/local/bin/opencode"
        )


def _client_server_env_and_root() -> tuple[dict[str, str], Path]:
    """The server environment the client builds, config included, and its review root.

    Both come from the functions `run()` itself calls. Restating the config here
    would make the probe blind to exactly the drift it exists to catch.
    """
    client = shipped_client()
    work = SMOKE_DIR / "client"
    snapshot = work / "inputs" / "repo_snapshot"
    snapshot.mkdir(parents=True, exist_ok=True)
    (snapshot / "example.py").write_text("value = 1\n", encoding="utf-8")
    tmp_dir, root = client.prepare_workspace(
        client.get_reviewer_definition("opencode"), "review", work / "inputs", work / "out"
    )
    config = client._opencode_config(PROBE_MODEL, None)
    return client._server_env(tmp_dir, api_key=PROBE_API_KEY, config=config), root


def _prove_effective_permissions(env: dict[str, str], root: Path) -> None:
    client = shipped_client()
    password = env["OPENCODE_PASSWORD"]
    logs = client._ServerLog(password=password)
    try:
        process, base_url, threads = client._start_server(
            root, "/usr/local/bin/opencode", env, logs
        )
    except client.OpenCodeClientError as exc:
        fail(f"{exc}{client._server_log_detail(logs)}")
    try:
        # Since v2.2.7 agent.list returns the agents loaded so far and agent.get
        # never waited, so poll until the config plugin has registered ours.
        deadline = time.monotonic() + 30.0
        while not any(
            entry.get("id") == "ai-reviewer"
            for entry in client._request_json(
                base_url, "GET", "api/agent", password=password, timeout=30.0
            )["data"]
        ):
            if time.monotonic() > deadline:
                fail("OpenCode did not register ai-reviewer within 30 seconds")
            time.sleep(0.05)
        agent = client._response_data(
            client._request_json(
                base_url,
                "GET",
                "api/agent/ai-reviewer",
                password=password,
                timeout=30.0,
            )
        )
        rules = agent.get("permissions")
        if not isinstance(rules, list):
            fail("OpenCode did not return native agent permissions")
        if effective_wildcard_effect(rules, "external_directory") != "deny":
            fail("the real agent did not retain the external_directory deny")
        for permission in ("read", "glob", "grep"):
            if effective_wildcard_effect(rules, permission) != "allow":
                fail(f"the real agent did not allow {permission}")
        # The client's own session request, so the probe sees any drift in it.
        session_id = client._create_session(
            base_url, root, password=password, model=PROBE_MODEL, effort=None
        )
        stored = client._response_data(
            client._request_json(
                base_url,
                "GET",
                f"api/session/{session_id}",
                password=password,
                timeout=30.0,
            )
        )
        if {"action": "external_directory", "resource": "*", "effect": "deny"} not in (
            stored.get("permissions", [])
        ):
            fail("the real session did not retain the explicit external_directory deny")
        print(
            "OPENCODE_V2_EVIDENCE "
            + client._clean(
                json.dumps(
                    {
                        "agent": agent,
                        "session": stored,
                    }
                ),
                password,
            )
        )
    finally:
        client._stop_server(process, threads)
    client._assert_no_ripgrep_fetch(logs)


def _prove_search_tools() -> None:
    env, root = _client_server_env_and_root()
    _prove_pinned_rg(env)
    _prove_pinned_opencode()
    _prove_effective_permissions(env, root)


def stock(_install: Path, _scratch: Path) -> Cases:
    invalid_answers = [
        ("malformed", '{"outer":{"findings":[]} BROKEN', "text"),
        ("ambiguous", '{"findings":[]} {"findings":[]}', "text"),
        ("empty", "", "text"),
        ("reasoning", '{"findings":[]}', "reasoning-only"),
        ("provider", "", "provider-error"),
    ]
    benign_lookups: list[tuple[str, str, dict[str, Any]]] = [
        ("missing-read", "read", {"path": "missing.py"}),
        ("no-match-grep", "grep", {"pattern": "PREFLIGHT_NO_SUCH_MARKER"}),
        ("missing-grep", "grep", {"pattern": GREP_MARKER, "path": "missing"}),
        ("missing-glob", "glob", {"pattern": "**/*.py", "path": "missing"}),
    ]
    efforts = sorted(shipped_client().EFFORT_LEVELS)
    return [
        ("search-tools", _prove_search_tools),
        ("missing-rg", _prove_missing_rg_stops_before_provider),
        ("review", partial(_prove_batch, "review")),
        ("critique", partial(_prove_batch, "critique")),
        *((f"critique-{e}", partial(_prove_batch, "critique", effort=e)) for e in efforts),
        *((case[0], partial(_prove_failure, *case)) for case in invalid_answers),
        ("injected-agent", _prove_agent_catalog_check_fires),
        ("external-read", partial(_prove_outside_denial, "external-read", "read")),
        ("external-edit", partial(_prove_outside_denial, "external-edit", "edit")),
        *((case[0], partial(_prove_benign_outcome, *case)) for case in benign_lookups),
        ("rg-execution", _prove_rg_execution_and_credential_scrubbing),
    ]


def faults(_install: Path, _scratch: Path) -> Cases:
    return [
        ("read-control", _prove_read_control),
        ("read-fault", _prove_read_fault),
        ("read-recovered", _prove_read_recovery),
    ]


def main() -> int:
    if sys.argv[1:2] == ["--client"]:
        return drive_client(json.loads(sys.argv[2]), sys.argv[3])
    os.environ["PATH"] = FIXED_PATH
    return smoke_harness.main("OPENCODE", {"stock": stock, "faults": faults})


if __name__ == "__main__":
    raise SystemExit(main())
