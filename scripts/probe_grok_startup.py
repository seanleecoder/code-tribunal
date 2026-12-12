"""Observe the unified Grok CLI's inference requests in a networkless container.

Use probe_grok_startup.sh. The loopback server deliberately refuses authentication.
This tests startup and the tool declarations sent to a model, not tool execution.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

MODEL = "grok-4.7"
DUMMY = "xai-" + "0" * 64
PROMPT = "begin-probe\n" + "x" * 499_978 + "\nend-probe"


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
            print(message["role"], len(content), "chars", "full prompt", prompt in content)
        kinds.append(check_request(body, stage, prompt))
    if "stage" not in kinds or kinds.count("title") > 1:
        raise ValueError(f"unexpected inference requests {kinds}")
    print(f"{stage} request types {kinds}")


def probe(version: str, stage: str, text: str, work: Path) -> None:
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
        raise ValueError("no loopback request observed")
    check_requests(requests, stage, text)
    if result.returncode <= 0:
        raise ValueError("expected a nonzero CLI exit after the intentional 401")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        text = PROMPT if sys.argv[3] == "full" else "short control prompt"
        probe(sys.argv[1], sys.argv[2], text, Path(directory))
