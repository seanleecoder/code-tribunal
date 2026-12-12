"""Observe the unified Grok CLI's first inference request in a networkless container.

Use probe_grok_startup.sh. The loopback server deliberately refuses authentication.
This tests startup and the tool declarations sent to a model, not tool execution.
"""

from __future__ import annotations

import json
import select
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

MODEL = "grok-4.7"
DUMMY = "xai-" + "0" * 64
PROMPT = "begin-probe\n" + "x" * 499_978 + "\nend-probe"


def check_request(body: dict, stage: str) -> None:
    if body.get("model") != MODEL:
        raise ValueError("unexpected model")
    messages = body.get("messages", body.get("input"))
    if json.dumps(PROMPT)[1:-1] not in json.dumps(messages):
        raise ValueError("full prompt missing")
    names = set()
    for tool in body.get("tools", []):
        if tool.get("type") != "function":
            raise ValueError("unexpected hosted tool")
        names.add(tool.get("function", tool)["name"])
    print(f"{stage} offered tools {sorted(names)}")
    if stage == "review":
        if "read_file" not in names or names - {"read_file", "grep"}:
            raise ValueError("review requires read_file and permits only read_file and grep")
    elif names:
        raise ValueError("critique must offer no tools")


def report_auth_methods(root: Path, env: dict[str, str]) -> None:
    """On a missing request, inspect only the advertised ACP methods. Never log in."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": 1, "clientCapabilities": {}},
    }
    with subprocess.Popen(
        ["grok", "agent", "--no-leader", "stdio"],
        cwd=root,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as proc:
        try:
            proc.stdin.write(json.dumps(request) + "\n")
            proc.stdin.flush()
            if select.select([proc.stdout], [], [], 10)[0]:
                line = proc.stdout.readline()
                result = json.loads(line or "{}").get("result", {})
                print("ACP auth methods", [m["id"] for m in result.get("authMethods", [])])
        finally:
            proc.kill()


def probe(version: str, stage: str, profile: str, work: Path) -> None:
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            requests.append((self.path, self.headers.get("Authorization"), data))
            self.send_error(401, "deliberate probe refusal")

    root = work / "root"
    root.mkdir()
    if stage == "review":
        (root / "fixture.txt").write_text("only in the review snapshot\n")
    prompt = work / "prompt"
    prompt.write_text(PROMPT)
    home = work / "home"
    home.mkdir()
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(home),
            "GROK_HOME": str(home / ".grok"),
            "GROK_DISABLE_AUTOUPDATER": "1",
            "GROK_TELEMETRY_ENABLED": "0",
            "GROK_XAI_API_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "XAI_API_KEY": DUMMY,
        }
        model = MODEL
        if profile == "configured":
            model = "tribunal-probe"
            config = Path(env["GROK_HOME"]) / "config.toml"
            config.parent.mkdir()
            config.write_text(
                f'[model.{model}]\nmodel = "{MODEL}"\n'
                f'base_url = "{env["GROK_XAI_API_BASE_URL"]}"\n'
                'env_key = "XAI_API_KEY"\napi_backend = "chat_completions"\n'
                "supports_backend_search = false\n"
            )
        actual = subprocess.check_output(
            ["grok", "--version"], env=env, cwd=root, text=True, timeout=15
        )
        print(stage, profile, actual.strip(), flush=True)
        if actual.split()[:2] != ["grok", version] or "[unified]" not in actual:
            raise ValueError("wrong Grok version or channel")
        # A nonempty allowlist avoids empty-list defaults. A deny wins on overlap.
        denied = "search_tool,use_tool"
        if stage == "critique":
            denied += ",read_file,grep"
        command = [
            "grok",
            "--prompt-file",
            str(prompt),
            "--model",
            model,
            "--output-format",
            "stream-json",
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
        ]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run(
                command,
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
                text=True,
                check=False,
            )
        finally:
            server.shutdown()
            thread.join()
    print(f"{stage} exit {result.returncode}, loopback POST count {len(requests)}")
    if result.stderr:
        print("diagnostic", repr(result.stderr[-1200:].replace(DUMMY, "[dummy]")))
    if not requests:
        print("output tail", repr(result.stdout[-700:].replace(DUMMY, "[dummy]")))
        report_auth_methods(root, env)
        raise ValueError("no loopback request observed")
    for path, auth, data in requests:
        print(f"{stage} POST {path} ({len(data)} bytes)")
        if path not in {"/v1/chat/completions", "/v1/responses"} or auth != f"Bearer {DUMMY}":
            raise ValueError("unexpected API path or authentication")
        check_request(json.loads(data), stage)
    if result.returncode <= 0:
        raise ValueError("expected a nonzero CLI exit after the intentional 401")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        probe(sys.argv[1], sys.argv[2], sys.argv[3], Path(directory))
