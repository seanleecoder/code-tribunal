"""Observe the unified Grok CLI's inference requests in a networkless container.

Use probe_grok_startup.sh. The loopback server refuses short controls and
scripts a fixture read and a final answer for the full-sized cases.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

MODEL = "grok-4.7"
DUMMY = "xai-" + "0" * 64
ANSWERS = {"review": '{"findings":[]}', "critique": '{"critiques":[]}'}
PROMPT = "begin-probe\n" + "x" * 7988 + "y" * 491_990 + "\nend-probe"


def check_request(body: dict, stage: str, prompt: str) -> str:
    """Distinguish the CLI's title call from its actual review or critique."""
    if body.get("model") != MODEL:
        raise ValueError("unexpected model")
    messages = body["messages"]
    names = set()
    for tool in body.get("tools", []):
        if tool.get("type") != "function":
            raise ValueError("unexpected hosted tool")
        names.add(tool["function"]["name"])
    print(f"{stage} offered tools {sorted(names)}")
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
        print(f"{stage} title received {len(prefix)} prompt bytes")
        return "title"
    if not any(
        message.get("role") == "user" and prompt in message["content"] for message in messages
    ):
        raise ValueError("full prompt missing")
    if stage == "review":
        # Grok translates its internal tool IDs to the provider's function names.
        if names != {"Read", "Grep"}:
            raise ValueError("expected exactly Read and Grep in review")
    elif names:
        raise ValueError("critique must offer no tools")
    return "stage"


def check_requests(requests: list, stage: str, prompt: str) -> None:
    kinds = []
    for path, auth, data in requests:
        print(f"{stage} POST {path} ({len(data)} bytes)")
        if path != "/v1/chat/completions" or auth != f"Bearer {DUMMY}":
            raise ValueError("unexpected API path or authentication")
        body = json.loads(data)
        for message in body["messages"]:
            content = message["content"]
            print(
                message["role"],
                len(content or ""),
                "chars",
                "full prompt",
                prompt in (content or ""),
            )
        kinds.append(check_request(body, stage, prompt))
    if "stage" not in kinds or kinds.count("title") > 1:
        raise ValueError(f"unexpected inference requests {kinds}")
    print(f"{stage} request types {kinds}")


def response_stream(answer: str, read_args: dict | None = None) -> bytes:
    """One Chat Completions turn, either a Read call or a final batch."""
    delta = {"content": answer}
    finish = "stop"
    if read_args:
        finish = "tool_calls"
        delta = {
            "tool_calls": [
                {
                    "index": 0,
                    "id": "call_fixture",
                    "type": "function",
                    "function": {
                        "name": "Read",
                        "arguments": json.dumps(read_args),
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


def check_success(stdout: str, stage: str, fixture: Path, sentinel: str) -> None:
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
    if not answers or [part["text"] for part in answers[-1] if part["type"] == "text"] != [
        ANSWERS[stage]
    ]:
        raise ValueError("unexpected final assistant message")
    calls = [e for e in events if e["type"] == "tool_call"]
    if stage == "critique" and calls:
        raise ValueError("unexpected critique tool call")
    if stage == "review":
        if [event.get("subtype") for event in calls] != ["started", "completed"]:
            raise ValueError("expected one started and completed fixture call")
        for event in calls:
            read = event["tool_call"]["readToolCall"]
            if event["call_id"] != "call_fixture" or read["args"]["path"] != str(fixture):
                raise ValueError("fixture call ID or path mismatch")
        success = calls[-1]["tool_call"]["readToolCall"]["result"]["success"]
        if success["path"] != str(fixture) or success["content"] != sentinel + "\n":
            raise ValueError("fixture result mismatch")
        print("Verified fixture path, call ID and content in the CLI stream")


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
    fixture = work / "root" / "fixture.txt"
    outside = work / "excluded" / "sample.txt"
    outside.parent.mkdir()
    outside.write_text((sentinel if scenario == "denied" else secrets.token_hex(24)) + "\n")
    if scenario == "denied":
        fixture = outside
    read_sent = False
    read_returned = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            nonlocal read_sent, read_returned
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            requests.append((self.path, self.headers.get("Authorization"), data))
            body = json.loads(data)
            if text != PROMPT or check_request(body, stage, text) == "title":
                self.send_error(401, "deliberate probe refusal")
                return
            read_args = None
            if stage == "review" and not read_sent:
                read_args = {"path": str(fixture)}
                read_sent = True
            elif stage == "review":
                for message in body["messages"]:
                    if (
                        message.get("role") == "tool"
                        and message.get("tool_call_id") == "call_fixture"
                    ):
                        read_returned = sentinel in json.dumps(message.get("content"))
                        print("fixture read returned", read_returned)
            payload = response_stream(ANSWERS[stage], read_args)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    root = work / "root"
    root.mkdir()
    if stage == "review":
        (root / "fixture.txt").write_text(
            "ordinary text\n" if scenario == "denied" else sentinel + "\n"
        )
    prompt = work / "prompt"
    prompt.write_text(text)
    home = work / "home"
    home.mkdir()
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(home),
            "GROK_HOME": str(home / ".grok"),
            "GROK_AGENT_HOST_RUNTIME_DIR": "/opt/grok-runtime",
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
        )
        actual = subprocess.check_output(
            ["grok", "--version"], env=env, cwd=root, text=True, timeout=15
        )
        print(stage, len(text), "bytes", actual.strip(), flush=True)
        if actual.split()[:2] != ["grok", version] or "[unified]" not in actual:
            raise ValueError("wrong Grok version or channel")
        # A nonempty allowlist avoids empty-list defaults. A deny wins on overlap.
        denied = "search_tool,use_tool"
        if stage == "critique":
            denied += ",read_file,grep"
        command = [
            "grok",
            "--verbatim",
            "--prompt-file",
            str(prompt),
            "--model",
            model,
            "--output-format",
            "stream-json",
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
            "MCPTool(*)",
            "--deny",
            "Bash(*)",
            "--deny",
            "Edit(**)",
        ]
        if scenario == "strict":
            command.extend(["--sandbox", "strict"])
        if stage == "review":
            command.extend(
                ["--deny", f"Read({outside.parent}/**)", "--deny", f"Grep({outside.parent}/**)"]
            )
            command.extend(["--allow", f"Read({root}/**)", "--allow", f"Grep({root}/**)"])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = _run_adapter_process(command, env, timeout_seconds=60, cwd=root)
        finally:
            server.shutdown()
            thread.join()
    for _ in range(20):
        if not live_children():
            break
        time.sleep(0.1)
    print("live processes after runner cleanup", live_children())
    runtime = Path(env["GROK_AGENT_HOST_RUNTIME_DIR"])
    print(
        "runtime notices",
        [
            path.relative_to(runtime).as_posix()
            for path in runtime.rglob("*")
            if path.name.lower().startswith(("license", "notice", "third-party", "third_party"))
        ][:20],
    )
    print(f"{stage} exit {result.returncode}, loopback POST count {len(requests)}")
    if text == PROMPT:
        help_text = subprocess.check_output(["grok", "--help"], cwd=root, env=env, text=True)
        print("title options", [line for line in help_text.splitlines() if "title" in line.lower()])
    if result.stderr:
        print("diagnostic", repr(result.stderr[-1200:].replace(DUMMY, "[dummy]")))
    if not requests:
        print("output tail", repr(result.stdout[-700:].replace(DUMMY, "[dummy]")))
        raise ValueError("no loopback request observed")
    check_requests(requests, stage, text)
    if scenario == "denied":
        print(
            "Read events",
            [
                event
                for line in result.stdout.splitlines()
                if (event := json.loads(line)).get("type") == "tool_call"
            ],
        )
        if sentinel in result.stdout or any(sentinel.encode() in data for _, _, data in requests):
            raise ValueError("excluded fixture content returned")
        outcomes = [
            message.get("content")
            for _, _, data in requests
            for message in json.loads(data)["messages"]
            if message["role"] == "tool" and message.get("tool_call_id") == "call_fixture"
        ]
        print("Read policy result", repr(outcomes)[:500])
        if not read_sent or not any("denied" in str(item).lower() for item in outcomes):
            raise ValueError("no explicit denial evidence")
        return
    if text == PROMPT:
        if result.returncode != 0:
            raise ValueError("scripted response failed")
        if stage == "review" and not read_returned:
            raise ValueError("no content-bearing result for the fixture call")
        check_success(result.stdout, stage, fixture, sentinel)
    elif result.returncode <= 0:
        raise ValueError("expected a nonzero CLI exit after the intentional 401")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        probe(sys.argv[1], sys.argv[2], sys.argv[3], Path(directory))
