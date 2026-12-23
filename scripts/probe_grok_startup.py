"""Observe the unified Grok CLI's inference requests in a networkless container.

Use probe_grok_startup.sh. The loopback server refuses short controls and
scripts fixture calls and final answers or stalls for timeout controls.
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_TOOLS = ("repo__read_file", "repo__grep", "repo__list_dir")
REPO_SERVER = "/opt/ai-review/src/ai_review/codex_repo_tools.py"
MODEL = "grok-4.7"
DUMMY = "xai-" + "0" * 64
ANSWERS = {"review": '{"findings":[]}', "critique": '{"critiques":[]}'}
PROMPT = "begin-probe\n" + "x" * 7988 + "y" * 491_990 + "\nend-probe"
SANDBOX_PROFILE = "landlock-probe"
RUNTIME_DIR = "/opt/grok-runtime"
# strict is the only built-in base that limits reads. A deny list would require
# Bubblewrap. Child networking stays on so the profile tests file access alone.
SANDBOX_CONFIG = (
    f'[profiles.{SANDBOX_PROFILE}]\nextends = "strict"\n'
    f'restrict_network = false\nread_write = ["{RUNTIME_DIR}"]\n'
)


def repo_config(root: Path) -> str:
    """The packaged server rejects unexpected variables before serving any calls."""
    args = ["-I", REPO_SERVER, "--root", str(root)]
    return (
        '\n[mcp_servers.repo]\ncommand = "/usr/local/bin/python3"\n'
        f"args = {json.dumps(args)}\n"
        "env = {}\n"
    )


def check_server_refusal(home: Path, stderr: str) -> None:
    """Surface refusals without echoing child diagnostics or environment values."""
    marker = "refusing to start with unexpected environment:"

    def check_line(line: str) -> None:
        if marker in line:
            print(
                "repository server rejected environment",
                "XAI_API_KEY named",
                "XAI_API_KEY" in line,
                "GROK_* named",
                "GROK_" in line,
            )
            raise ValueError("packaged repository server refused its environment")

    for line in stderr.splitlines():
        check_line(line)
    for path in home.rglob("*.log"):
        if path.is_file():
            with path.open(errors="replace") as log:
                for line in log:
                    check_line(line)


def landlock_abi() -> int:
    """The kernel's Landlock ABI, or -1 when it or the container refuses the call."""
    create_ruleset, version_flag = 444, 1
    return ctypes.CDLL(None, use_errno=True).syscall(create_ruleset, None, 0, version_flag)


def check_sandbox_applied(home: Path) -> None:
    """Built-in profiles can continue unenforced, so require the CLI's own event."""
    log = home / ".grok/sessions/sandbox-events.jsonl"
    lines = log.read_text().splitlines() if log.is_file() else []
    events = [json.loads(line) for line in lines if line.strip()]
    print("sandbox events", [(e.get("event_type"), e.get("enforced")) for e in events])
    if not any(e.get("profile") == SANDBOX_PROFILE and e.get("enforced") is True for e in events):
        raise ValueError("no evidence that the sandbox profile was enforced")


def check_request(body: dict, stage: str, prompt: str, *, mcp: bool = False) -> str:
    """Distinguish the CLI's title call from its actual review or critique."""
    if body.get("model") != MODEL:
        raise ValueError("unexpected model")
    messages = body["messages"]
    names = set()
    for tool in body.get("tools", []):
        if tool.get("type") != "function":
            raise ValueError("unexpected hosted tool")
        name = tool["function"]["name"]
        if name in names:
            raise ValueError("duplicate tool")
        names.add(name)
    if names == {"session_title"} and any(
        message.get("role") == "system"
        and message["content"].startswith("You are tasked with generating the session title.")
        for message in messages
    ):
        # Observed with this ASCII fixture only. Measure what reaches the
        # provider even when the title request gets an HTTP 401.
        prefix = prompt[:8000]
        users = [m["content"] for m in messages if m["role"] == "user"]
        if len(messages) != 2 or users != [f"<user_query>\n{prefix}\n</user_query>"]:
            raise ValueError("unexpected title request content")
        return "title"
    # Grok translates its internal tool IDs to the provider's function names.
    expected = set()
    if stage == "review":
        expected = set(REPO_TOOLS) if mcp else {"Read", "Grep"}
    if not any(
        message.get("role") == "user" and prompt in message["content"] for message in messages
    ):
        # Report the tool surface independently even when the prompt fails.
        print(stage, "tool count", len(names), "matches expected set", names == expected)
        raise ValueError("full prompt missing")
    if names != expected:
        raise ValueError(f"{stage} expected tools {sorted(expected)}, got {sorted(names)}")
    return "stage"


def check_requests(requests: list, stage: str, prompt: str, *, mcp: bool = False) -> None:
    kinds = []
    for path, auth, data in requests:
        print(f"{stage} POST {path} ({len(data)} bytes)")
        if path != "/v1/chat/completions" or auth != f"Bearer {DUMMY}":
            raise ValueError("unexpected API path or authentication")
        body = json.loads(data)
        kind = check_request(body, stage, prompt, mcp=mcp)
        if kind == "title":
            print(f"{stage} title received {len(prompt[:8000])} prompt bytes")
        else:
            print(f"{stage} offered tools", [t["function"]["name"] for t in body.get("tools", [])])
        kinds.append(kind)
    if "stage" not in kinds or kinds.count("title") > 1:
        raise ValueError(f"unexpected inference requests {kinds}")
    print(f"{stage} request types {kinds}")


def response_stream(answer: str, tool_args: dict | None = None, tool: str = "Read") -> bytes:
    """One Chat Completions turn, either a fixture call or a final batch."""
    delta = {"content": answer}
    finish = "stop"
    if tool_args:
        finish = "tool_calls"
        delta = {
            "tool_calls": [
                {
                    "index": 0,
                    "id": "call_fixture",
                    "type": "function",
                    "function": {
                        "name": tool,
                        "arguments": json.dumps(tool_args),
                    },
                }
            ]
        }
    chunks = []
    for part, reason in (({"role": "assistant"}, None), (delta, None), ({}, finish)):
        chunk = {
            "id": f"chatcmpl-{finish}",
            "object": "chat.completion.chunk",
            "model": MODEL,
            "created": 1,
            "choices": [{"index": 0, "delta": part, "finish_reason": reason}],
        }
        chunks.append("data: " + json.dumps(chunk) + "\n\n")
    return ("".join(chunks) + "data: [DONE]\n\n").encode()


class AcpFailure(ValueError):
    """Fixed diagnostic only. Never include a peer's message or environment."""


def acp_exchange(reader, writer, root: Path | None) -> list[dict]:
    """One ACP v1 turn. The supervising process also bounds time and output."""
    updates = []
    remaining = 8 * 1024 * 1024

    def send(message):
        writer.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
        writer.flush()

    def receive(method):
        nonlocal remaining
        while True:
            line = reader.readline(1024 * 1024 + 1)
            if not line and method == "shutdown":
                return None
            remaining -= len(line)
            if not line.endswith(b"\n") or len(line) > 1024 * 1024 or remaining < 0:
                raise AcpFailure(f"truncated or oversized ACP exchange during {method}")
            msg = json.loads(line)
            if msg.get("jsonrpc") != "2.0":
                raise AcpFailure("wrong JSON-RPC version")
            if "method" not in msg:
                return msg
            if "id" in msg:
                if method == "shutdown":
                    raise AcpFailure("request after terminal ACP reply")
                if msg["method"] == "session/request_permission":
                    reply = {"result": {"outcome": {"outcome": "cancelled"}}}
                else:
                    reply = {"error": {"code": -32601, "message": "no client capability"}}
                send({"id": msg["id"], **reply})
                raise AcpFailure("agent requested delegated access")
            if (
                "result" in msg
                or "error" in msg
                or not isinstance(msg["method"], str)
                or not msg["method"]
                or not isinstance(msg.get("params", {}), (dict, list))
            ):
                raise AcpFailure("ambiguous ACP notification")
            # ACP extensibility: unrecognized one-way notifications require
            # no action. Only session/update can contribute turn evidence.
            if msg["method"] != "session/update":
                continue
            event = msg["params"]
            if method not in {"session/new", "session/prompt", "shutdown"}:
                raise AcpFailure("unexpected session update")
            if method != "session/prompt" and event["update"]["sessionUpdate"] not in ACP_METADATA:
                raise AcpFailure("activity outside prompt")
            updates.append(event)

    def request(number, method, params):
        send({"id": number, "method": method, "params": params})
        msg = receive(method)
        if type(msg.get("id")) is not int or msg["id"] != number:
            raise AcpFailure(f"mismatched ACP reply ID during {method}")
        if ("result" in msg) == ("error" in msg):
            raise AcpFailure(f"ambiguous ACP reply during {method}")
        if "error" in msg:
            error = msg["error"]
            code = error.get("code")
            label = code if type(code) is int and -32768 <= code < 0 else "other"
            # Never echo free-form messages or error.data from the agent.
            words = str(error.get("message", "")).lower()
            terms = [
                term
                for term in (
                    "auth",
                    "model",
                    "permission",
                    "mcp",
                    "capability",
                    "config",
                    "workspace",
                    "network",
                )
                if term in words
            ]
            raise AcpFailure(f"ACP error {label} during {method}, message terms {terms}")
        return msg["result"]

    init = request(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}})
    if init.get("protocolVersion") != 1:
        raise AcpFailure("incompatible ACP version")
    if init.get("authMethods"):
        if not any(item["id"] == "xai.api_key" for item in init["authMethods"]):
            raise AcpFailure("no synthetic API-key authentication method")
        request(2, "authenticate", {"methodId": "xai.api_key", "_meta": {"headless": True}})
    servers = []
    if root is not None:
        servers.append(
            {
                "name": "repo",
                "command": "/usr/local/bin/python3",
                "args": ["-I", REPO_SERVER, "--root", str(root)],
                "env": [],
            }
        )
    session = request(3, "session/new", {"cwd": str(Path.cwd()), "mcpServers": servers})[
        "sessionId"
    ]
    if not isinstance(session, str) or not session:
        raise AcpFailure("missing ACP session")
    result = request(
        4,
        "session/prompt",
        {
            "sessionId": session,
            "prompt": [{"type": "text", "text": PROMPT}],
        },
    )
    if result.get("stopReason") != "end_turn":
        raise AcpFailure("incomplete ACP turn")
    writer.close()
    if receive("shutdown") is not None:
        raise AcpFailure("duplicate terminal ACP reply")
    if any(update["sessionId"] != session for update in updates):
        raise AcpFailure("mismatched ACP session")
    return [event["update"] for event in updates]


ACP_METADATA = {
    "available_commands_update",
    "current_mode_update",
    "config_option_update",
    "session_info_update",
    "usage_update",
}


def acp_driver(root: str, flags: list[str]) -> int:
    # Grok shares the driver's process group and the runner's bounded stderr
    # capture. stdout is private to the probe. No peer diagnostics go to CI.
    command = ["grok", *flags, "agent", "stdio"]
    try:
        if os.environ.get("XAI_API_KEY") != DUMMY or not os.environ.get(
            "GROK_XAI_API_BASE_URL", ""
        ).startswith("http://127.0.0.1:"):
            raise AcpFailure("expected the synthetic loopback environment")
        help_result = subprocess.run(command + ["--help"], stdout=subprocess.PIPE, timeout=10)
        if help_result.returncode:
            raise AcpFailure("agent stdio or required options unsupported")
        if b"stdio" not in help_result.stdout:
            raise AcpFailure("could not verify agent stdio in command help")
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            updates = acp_exchange(proc.stdout, proc.stdin, None if root == "-" else Path(root))
            if proc.wait(timeout=5):
                raise AcpFailure("nonzero ACP exit")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        print(json.dumps(updates))
        return 0
    except AcpFailure as exc:
        print(str(exc))
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        subprocess.TimeoutExpired,
    ) as exc:
        print("ACP protocol or process failure", type(exc).__name__)
    return 1


def check_acp_provider_call(requests: list) -> None:
    calls = [
        call
        for _, _, data in requests
        for message in json.loads(data)["messages"]
        if message["role"] == "assistant"
        for call in message.get("tool_calls") or []
    ]
    if (
        len(calls) != 1
        or calls[0]["id"] != "call_fixture"
        or calls[0]["function"]["name"] != "repo__read_file"
        or json.loads(calls[0]["function"]["arguments"]) != {"path": "fixture.txt"}
    ):
        raise ValueError("missing correlated ACP provider call")


def check_acp_updates(updates: list[dict], stage: str, sentinel: str) -> None:
    """Require one completed relative read in review and only the scripted answer."""
    answer = []
    started = False
    completed = False
    for event in updates:
        kind = event["sessionUpdate"]
        if kind in ACP_METADATA:
            continue
        if kind == "agent_message_chunk":
            if event["content"]["type"] != "text" or (stage == "review" and not completed):
                raise ValueError("unexpected ACP answer chunk")
            answer.append(event["content"]["text"])
            continue
        if stage != "review" or kind not in {"tool_call", "tool_call_update"}:
            raise ValueError("unexpected ACP activity")
        if (
            completed
            or event["toolCallId"] != "call_fixture"
            or kind != ("tool_call_update" if started else "tool_call")
        ):
            raise ValueError("mismatched ACP tool evidence")
        # ACP updates can omit unchanged fields, but cannot change the call.
        for key, expected in (("name", "repo__read_file"), ("rawInput", {"path": "fixture.txt"})):
            if (not started or key in event) and event.get(key) != expected:
                raise ValueError("missing or changed ACP tool identity or input")
        started = True
        status = event.get("status", "pending")
        if status == "completed":
            output = event.get("rawOutput")
            if isinstance(output, dict) and (output.get("isError") or "error" in output):
                raise ValueError("contradictory ACP tool result")
            if sentinel not in json.dumps([output, event.get("content")]):
                raise ValueError("missing ACP fixture result")
            completed = True
        elif status not in {"pending", "in_progress"}:
            raise ValueError("failed ACP tool")
    if completed != (stage == "review") or "".join(answer) != ANSWERS[stage]:
        raise ValueError("incomplete ACP evidence or wrong answer")


def check_success(
    stdout: str,
    stage: str,
    fixture: Path,
    sentinel: str,
    tool: str = "Read",
    blocked: bool = False,
    sandboxed: bool = False,
) -> None:
    events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    print("stream events", [(e["type"], e.get("subtype")) for e in events])
    results = [e for e in events if e["type"] == "result"]
    if (
        len(results) != 1
        or results[0] is not events[-1]
        or results[0].get("subtype") != "success"
        or results[0].get("is_error") is not False
    ):
        raise ValueError("missing unambiguous terminal success")
    answers = [e["message"]["content"] for e in events if e["type"] == "assistant"]
    if len(answers) != 1 or [part["text"] for part in answers[0] if part["type"] == "text"] != [
        ANSWERS[stage]
    ]:
        raise ValueError("unexpected final assistant message")
    calls = [e for e in events if e["type"] == "tool_call"]
    if stage == "critique" and calls:
        raise ValueError("unexpected critique tool call")
    if stage == "review":
        if [event.get("subtype") for event in calls] != ["started", "completed"]:
            raise ValueError("expected one started and completed fixture call")
        if tool == "repo__read_file":
            for event in calls:
                action = event["tool_call"]["function"]
                if (
                    event["call_id"] != "call_fixture"
                    or action["name"] != tool
                    or json.loads(action["arguments"]) != {"path": fixture.name}
                ):
                    raise ValueError("unmatched repo call")
            # A required shape for the synthetic probe. Do not infer success
            # from an unknown MCP event or from a marker in an error message.
            outcome = calls[-1]["tool_call"]["function"].get("result", {})
            if set(outcome) != {"success"} or sentinel not in outcome["success"].get("content", ""):
                raise ValueError("missing unambiguous repo content")
            return
        key = "readToolCall" if tool == "Read" else "function"
        for event in calls:
            action = event["tool_call"][key]
            if tool == "Grep":
                args = json.loads(action["arguments"])
                if (
                    action["name"] != "grep"
                    or args["pattern"] != "needle"
                    or args["output_mode"] != "content"
                ):
                    raise ValueError("unexpected search call")
            else:
                args = action["args"]
            if event["call_id"] != "call_fixture" or args["path"] != str(fixture):
                raise ValueError("fixture call ID or path mismatch")
        result = calls[-1]["tool_call"][key]["result"]
        if blocked:
            message = result.get("error", {}).get("errorMessage", "")
            # The kernel's refusal has no fixed wording, unlike the CLI's policy.
            denied = bool(message) if sandboxed else message == "Permission denied"
            if not denied or "success" in result:
                raise ValueError("missing fixture permission denial")
        elif tool == "Read":
            success = result["success"]
            if success["path"] != str(fixture) or success["content"] != sentinel + "\n":
                raise ValueError("fixture result mismatch")
        else:
            success = result["success"]
            expected = {
                "path": str(fixture / "fixture.txt"),
                "matches": [{"line_number": 1, "content": "needle " + sentinel}],
            }
            if (
                success.get("type") != "GrepSearch"
                or success.get("exit_code") != 0
                or success.get("match_count") != 1
                or success.get("file_matches") != [expected]
            ):
                raise ValueError("search result mismatch")
        print("Verified fixture path, call ID and result in the CLI stream")


def check_outcome(
    requests: list,
    stdout: str,
    sentinel: str,
    tool: str,
    blocked: bool,
    sandboxed: bool = False,
) -> None:
    """Check what the provider learned, independently of CLI stream events."""
    outcomes = [
        message
        for _, _, data in requests
        for message in json.loads(data)["messages"]
        if message["role"] == "tool"
    ]
    if len(outcomes) != 1 or outcomes[0].get("tool_call_id") != "call_fixture":
        raise ValueError("expected one correlated fixture result")
    content = outcomes[0]["content"]
    if blocked:
        if sentinel in stdout or any(sentinel.encode() in data for _, _, data in requests):
            raise ValueError(
                f"{tool} returned excluded fixture content (at provider: {sentinel in content})"
            )
        policy = f"Tool `{tool}` was not executed: Denied by permission policy" in content
        if sandboxed:
            # A policy denial would hide whether the kernel confined the read.
            if policy or "denied" not in content.lower():
                raise ValueError(f"no kernel denial evidence: {content[:200]!r}")
        elif not policy:
            raise ValueError("no explicit denial evidence")
    elif sentinel not in content:
        raise ValueError("no content-bearing result for the fixture call")


def live_children() -> list[str]:
    """The probe is PID 1 in its private Docker PID namespace."""
    if os.getpid() != 1:
        raise RuntimeError("run inside the dedicated probe container")
    names = []
    for path in Path("/proc").glob("[0-9]*/status"):
        if path.parent.name == "1":
            continue
        try:
            status = dict(
                line.split(":", 1) for line in path.read_text().splitlines() if ":" in line
            )
        except FileNotFoundError:
            continue
        if not status["State"].strip().startswith("Z"):
            names.append(status["Name"].strip())
    return sorted(names)


def probe(version: str, stage: str, scenario: str, work: Path) -> None:
    # Use the image's group teardown and bounded captures, including on timeout.
    from ai_review.adapter_process import _run_adapter_process

    if live_children():
        raise RuntimeError("expected a fresh disposable container")
    text = "short control prompt" if scenario == "short" else PROMPT
    print("scenario", stage, scenario, flush=True)
    requests = []
    sentinel = secrets.token_hex(24)
    root = work / "root"
    root.mkdir()
    outside = work / "excluded"
    if scenario == "landlock-outside":
        # strict grants all of /tmp. Nothing in the profile grants /srv.
        outside = Path("/srv") / work.name
    outside.mkdir()
    sandboxed = scenario.startswith("landlock")
    if sandboxed:
        print("Landlock ABI", landlock_abi(), "bwrap present", shutil.which("bwrap") is not None)
    acp = scenario == "acp"
    mcp = scenario == "mcp" or (acp and stage == "review")
    cwd = root
    if mcp or acp:
        cwd = work / "empty"
        cwd.mkdir()
    blocked = scenario in {
        "denied",
        "outside",
        "grep-outside",
        "landlock-outside",
        "landlock-tmp",
    }
    tool = "Grep" if scenario.startswith("grep") else "Read"
    if mcp:
        tool = "repo__read_file"
    directory = outside if blocked else root
    fixture = directory if tool == "Grep" else directory / "fixture.txt"
    contents = ("needle " if tool == "Grep" else "") + sentinel + "\n"
    if stage == "review":
        (directory / "fixture.txt").write_text(contents)

    def snapshot():
        return {
            p: p.read_bytes() if p.is_file() else None
            for folder in {root, outside, cwd}
            for p in folder.rglob("*")
        }

    before = snapshot()
    stalled = threading.Event()
    release = threading.Event()
    tool_sent = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            nonlocal tool_sent
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            requests.append((self.path, self.headers.get("Authorization"), data))
            body = json.loads(data)
            try:
                kind = check_request(body, stage, text, mcp=mcp)
            except ValueError as exc:
                # Record the headless result independently of later MCP diagnostics.
                if mcp or acp:
                    print(scenario, "validation failed", exc)
                # Replay validation in the main thread after stopping the runner.
                self.send_error(400, "unexpected inference request")
                return
            if text != PROMPT or kind == "title":
                self.send_error(401, "deliberate probe refusal")
                return
            if scenario == "timeout":
                stalled.set()
                release.wait(timeout=35)
                return
            tool_args = None
            if stage == "review" and not tool_sent:
                tool_args = {"path": fixture.name if mcp else str(fixture)}
                if tool == "Grep":
                    tool_args.update(pattern="needle", output_mode="content")
                tool_sent = True
            payload = response_stream(ANSWERS[stage], tool_args, tool)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    prompt = work / "prompt"
    prompt.write_text(text)
    home = work / "home"
    home.mkdir()
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(home),
            "GROK_HOME": str(home / ".grok"),
            "GROK_AGENT_HOST_RUNTIME_DIR": RUNTIME_DIR,
            "GROK_DISABLE_AUTOUPDATER": "1",
            "GROK_TELEMETRY_ENABLED": "0",
            "GROK_XAI_API_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "XAI_API_KEY": DUMMY,
            "GROK_WORKFLOWS": "0",
            **{
                f"GROK_{source}_{feature}_ENABLED": "false"
                for source in ("CLAUDE", "CURSOR")
                for feature in ("HOOKS", "MCPS", "SKILLS", "RULES", "AGENTS")
            },
        }
        model = "tribunal-probe"
        config = Path(env["GROK_HOME"]) / "config.toml"
        config.parent.mkdir()
        config.write_text(
            f'[model.{model}]\nmodel = "{MODEL}"\n'
            f'base_url = "{env["GROK_XAI_API_BASE_URL"]}"\n'
            'env_key = "XAI_API_KEY"\napi_backend = "chat_completions"\n'
            "supports_backend_search = false\ncontext_window = 256000\n"
            + (repo_config(root) if scenario == "mcp" else "")
        )
        if sandboxed:
            (config.parent / "sandbox.toml").write_text(SANDBOX_CONFIG)
        actual = subprocess.check_output(
            ["grok", "--version"], env=env, cwd=cwd, text=True, timeout=15
        )
        print(stage, len(text), "bytes", actual.strip(), flush=True)
        if actual.split()[:2] != ["grok", version] or "[unified]" not in actual:
            raise ValueError("wrong Grok version or channel")
        # --tools only accepts built-ins. An unrecognized list restores defaults.
        # As in critique, deny the entire built-in allowlist for the server test.
        denied = "search_tool,use_tool"
        if stage == "critique" or mcp:
            denied += ",read_file,grep"
        command = [
            "--model",
            model,
            "--permission-mode",
            "dontAsk",
            "--no-memory",
            "--no-plan",
            "--no-subagents",
            "--disable-web-search",
            "--tools",
            "read_file,grep",
            "--disallowed-tools",
            denied,
            "--deny",
            "Bash(*)",
            "--deny",
            "Edit(**)",
        ]
        if mcp:
            for name in REPO_TOOLS:
                command.extend(["--allow", f"MCPTool({name})"])
        else:
            command.extend(["--deny", "MCPTool(*)"])
        if scenario == "strict":
            command.extend(["--sandbox", "strict"])
        if sandboxed:
            command.extend(["--sandbox", SANDBOX_PROFILE])
        if scenario == "denied":
            command.extend(["--deny", f"Read({outside}/**)"])
        if stage == "review" and not mcp:
            command.extend(["--allow", f"Read({root}/**)", "--allow", f"Grep({root}/**)"])
        if acp:
            command = [
                sys.executable,
                "-I",
                str(Path(__file__).resolve()),
                "--acp-driver",
                str(root) if mcp else "-",
                *command,
            ]
        else:
            command = [
                "grok",
                "--verbatim",
                "--prompt-file",
                str(prompt),
                "--output-format",
                "stream-json",
                *command,
            ]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = _run_adapter_process(
                command, env, timeout_seconds=25 if scenario == "timeout" else 60, cwd=cwd
            )
        except subprocess.TimeoutExpired:
            if not acp and (scenario != "timeout" or not stalled.is_set()):
                raise
            result = None
        finally:
            release.set()
            server.shutdown()
            thread.join()
    for _ in range(20):
        if not live_children():
            break
        time.sleep(0.1)
    survivors = live_children()
    print("live processes after runner cleanup", survivors)
    if survivors:
        raise ValueError("runner left live processes")
    if before != snapshot():
        raise ValueError("fixture workspace changed")
    if scenario == "timeout":
        if result is not None:
            raise ValueError("the stalled model request did not time out")
        check_requests(requests, stage, text)
        print("Verified runner timeout during a stage request")
        return
    if acp:
        if result is None:
            check_server_refusal(home, "")
            raise ValueError("ACP driver timed out")
        check_server_refusal(home, result.stderr)
        if result.returncode:
            print(
                "ACP CLI argument error",
                any(
                    flag in result.stderr
                    for flag in (
                        "unexpected argument",
                        "unrecognized subcommand",
                        "cannot be used with",
                    )
                ),
            )
            # Only the test driver's fixed diagnostics are written to stdout.
            if result.returncode == 1:
                print("ACP driver", result.stdout[:120])
            print("ACP loopback POST count", len(requests))
            if not requests:
                raise ValueError("ACP driver failed before any inference request")
        check_requests(requests, stage, text, mcp=mcp)
        if result.returncode:
            raise ValueError("ACP driver failed")
        if mcp:
            check_outcome(requests, result.stdout, sentinel, tool, False)
            check_acp_provider_call(requests)
        check_acp_updates(json.loads(result.stdout), stage, sentinel)
        print("Verified ACP turn", stage)
        return
    print(f"{stage} exit {result.returncode}, loopback POST count {len(requests)}")
    if mcp:
        check_server_refusal(home, result.stderr)
        if result.returncode:
            # Diagnostics happen after headless cleanup. Neither can stand in for
            # actual tool calls, and their output may include config values.
            for args in (["list"], ["doctor", "repo"]):
                report = _run_adapter_process(
                    ["grok", "mcp", *args, "--json"], env, timeout_seconds=40, cwd=cwd
                )
                print(
                    "mcp",
                    args[0],
                    "exit",
                    report.returncode,
                    "mentions repo",
                    '"repo"' in report.stdout,
                )
                try:
                    check_server_refusal(home, report.stderr)
                except ValueError:
                    # The diagnostic failure is separate from the headless request.
                    # Keep the latter as the blocking error.
                    break
    if result.stderr and not mcp:
        print("diagnostic", repr(result.stderr[-1200:].replace(DUMMY, "[dummy]")))
    if not requests:
        if not mcp:
            print("output tail", repr(result.stdout[-700:].replace(DUMMY, "[dummy]")))
        raise ValueError("no loopback request observed")
    if sandboxed:
        check_sandbox_applied(home)
    check_requests(requests, stage, text, mcp=mcp)
    if text == PROMPT:
        if result.returncode != 0:
            raise ValueError("scripted response failed")
        if stage == "review":
            check_outcome(requests, result.stdout, sentinel, tool, blocked, sandboxed)
        check_success(result.stdout, stage, fixture, sentinel, tool, blocked, sandboxed)
    elif result.returncode <= 0:
        raise ValueError("expected a nonzero CLI exit after the intentional 401")


if __name__ == "__main__":
    if sys.argv[1] == "--acp-driver":
        sys.exit(acp_driver(sys.argv[2], sys.argv[3:]))
    with TemporaryDirectory() as directory:
        probe(sys.argv[1], sys.argv[2], sys.argv[3], Path(directory))
