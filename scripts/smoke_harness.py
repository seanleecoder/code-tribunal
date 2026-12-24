"""Shared plumbing for the reviewer image gates (``smoke_image.sh``).

Each ``smoke_<seat>.py`` driver scripts one CLI's provider protocol and lists its
cases. This module holds what they share: the loopback provider's HTTP server,
case inputs, the instrumented ``adapter_runner`` process, the unreadable-file
fault and case collection. It never ships in the image.

Preparing inputs and running the adapter are separate steps, so a case may supply
other inputs than the copied snapshot that ``prepare_inputs`` writes.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

INSTALL_ROOT = Path("/opt/ai-review")
SCRATCH = Path("/smoke")
SENTINEL = "sentinel.txt"
SNAPSHOT_FILES = ("example.py", SENTINEL)
ADAPTER_TIMEOUT_SECONDS = 60
CASE_TIMEOUT_SECONDS = 90
# Leaves the last case its whole bound within the wrapper's 900 seconds.
BUDGET_SECONDS = 810
# What ``make_unreadable`` must report before a fault case proves anything.
UNREADABLE = {"mode": 0, "dac_override": False, "dac_read_search": False}

Reply = tuple[int, str, bytes]
Cases = Sequence[tuple[str, Callable[[], object]]]


def sse(events: Sequence[dict[str, Any]]) -> Reply:
    """A complete event stream whose events are named by their own ``type``."""
    body = b"".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode() for event in events
    )
    return 200, "text/event-stream", body


class LoopbackProvider:
    """A scripted provider on loopback; a subclass answers each POST in ``reply``."""

    base_path = ""
    get_reply: Reply = (404, "application/json", b"{}")

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.errors: list[str] = []
        lock = threading.Lock()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args: Any) -> None:
                pass

            def _send(self, status: int, content_type: str, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                self._send(*stub.get_reply)

            def do_HEAD(self) -> None:  # noqa: N802
                self._send(200, "application/json", b"")

            def do_POST(self) -> None:  # noqa: N802
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    request = json.loads(self.rfile.read(length) or b"{}")
                    with lock:
                        reply = stub.reply(urlsplit(self.path).path, request)
                except Exception as exc:  # recorded; the case reports it
                    stub.errors.append(f"{type(exc).__name__}: {exc}")
                    reply = (500, "application/json", b'{"type":"error"}')
                self._send(*reply)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def reply(self, path: str, request: dict[str, Any]) -> Reply:
        raise NotImplementedError

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}{self.base_path}"

    def __enter__(self) -> LoopbackProvider:
        self.thread.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def finding_batch(**changes: Any) -> dict[str, Any]:
    """One valid finding on ``example.py``."""
    finding = {
        "location": {
            "path": "example.py",
            "side": "new",
            "start_line": 1,
            "end_line": 1,
            "symbol": None,
        },
        "severity": "minor",
        "category": "correctness",
        "title": "Probe finding",
        "body": "Scripted probe.",
        "evidence": ["example = 1"],
        "suggestion": None,
    }
    return {"findings": [{**finding, **changes}]}


def make_unreadable(path: Path) -> dict[str, Any]:
    """Deny this process and its children a file; report whether the denial holds.

    Called in the process the CLI inherits from, so a fault case can prove that
    the file is unreadable rather than assume it.
    """
    path.chmod(0)
    lines = Path("/proc/self/status").read_text().splitlines()
    caps = next(int(line.split()[1], 16) for line in lines if line.startswith("CapEff:"))
    return {
        "mode": path.stat().st_mode & 0o7777,
        "dac_override": bool(caps >> 1 & 1),
        "dac_read_search": bool(caps >> 2 & 1),
    }


def prepare_inputs(
    install: Path, work: Path, seat: str, *, sentinel: str | None = None, **reviewer: Any
) -> str:
    """Write a case's input bundle; return its snapshot-only sentinel.

    Only the copied snapshot holds that value: not the prompt, the diff, the
    script or the stub's answer, so seeing it proves a repository read.
    """
    # Deferred: main() puts the install root's package on sys.path first.
    from ai_review.config import load_config  # noqa: PLC0415
    from ai_review.input_bundle import prepare_local_bundle  # noqa: PLC0415

    sentinel = sentinel or secrets.token_hex(24)
    source = work / "source"
    source.mkdir(parents=True)
    (source / "example.py").write_text("example = 1\n")
    (source / SENTINEL).write_text(sentinel)
    diff = work / "change.diff"
    diff.write_text("--- a/example.py\n+++ b/example.py\n@@ -1 +1 @@\n-example = 0\n+example = 1\n")
    config = load_config(install / "config/review.yaml")
    changed = replace(
        config.reviewers[seat],
        timeout_seconds=ADAPTER_TIMEOUT_SECONDS,
        critique_timeout_seconds=ADAPTER_TIMEOUT_SECONDS,
        **reviewer,
    )
    config = replace(config, reviewers={**config.reviewers, seat: changed})
    prepare_local_bundle(config, diff, source, work / "inputs")
    shutil.rmtree(source)
    return sentinel


@dataclass(frozen=True)
class AdapterRun:
    """What one instrumented ``adapter_runner`` process did."""

    exit: int
    stderr: str
    # ``root`` and, for a fault case, ``fault``: ``make_unreadable``'s report.
    launch: dict[str, Any]
    # The CLI's ``stdout``, ``stderr`` and ``returncode``, and the snapshot's
    # ``files`` as hex after it exited.
    cli: dict[str, Any]
    outcome: dict[str, Any]


def run_adapter(
    install: Path,
    work: Path,
    seat: str,
    stage: str,
    provider: LoopbackProvider,
    *,
    url_variable: str,
    arguments: Sequence[str] = (),
    fault: bool = False,
    path: str | None = None,
) -> AdapterRun:
    """Run the image's own ``adapter_runner`` in a child process.

    Registry argv, workspace setup, environment scrubbing and admission stay
    real. ``url_variable`` redirects the provider; ``arguments`` follow the
    registry's own.
    """
    from ai_review.adapter_artifacts import _output_file  # noqa: PLC0415

    certificates = {
        name: os.environ[name]
        for name in ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
        if name in os.environ
    }
    if os.environ.get("AI_REVIEW_PACKAGED_RUNTIME") == "1" and not (
        certificates.get("SSL_CERT_FILE") and certificates.get("REQUESTS_CA_BUNDLE")
    ):
        raise AssertionError("the packaged smoke requires SSL_CERT_FILE and REQUESTS_CA_BUNDLE")
    settings = {
        "seat": seat,
        "stage": stage,
        "work": str(work),
        "environment": {url_variable: provider.url},
        "arguments": list(arguments),
        "fault": fault,
    }
    with provider:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), json.dumps(settings)],
            env={
                **certificates,
                "PATH": path or os.environ["PATH"],
                "PYTHONPATH": str(install / "src"),
                "HOME": str(work / "home"),
                "OPENROUTER_API_KEY": "smoke-dummy-not-a-credential",
                "AI_REVIEW_INPUT_DIR": str(work / "inputs"),
                "AI_REVIEW_OUTPUT_DIR": str(work / "out"),
            },
            capture_output=True,
            text=True,
            timeout=CASE_TIMEOUT_SECONDS,
            check=False,
        )
    try:
        launch, cli, outcome = (
            json.loads((work / name).read_text())
            for name in ("launch.json", "cli.json", f"out/{_output_file(stage, seat)}")
        )
    except FileNotFoundError as exc:
        raise AssertionError(
            f"the runner wrote no {Path(exc.filename).name}: {result.stderr[-2000:]}"
        ) from exc
    return AdapterRun(result.returncode, result.stderr, launch, cli, outcome)


def drive_adapter(settings: dict[str, Any]) -> int:
    """The child process: the shipped runner, observed at its launch and its exit."""
    from ai_review import adapter_runner as runner  # noqa: PLC0415

    work = Path(settings["work"])
    launch: dict[str, Any] = {}
    original_prepare = runner.prepare_shell_adapter
    original_run = runner._run_adapter_process

    def prepare(definition: Any, stage: str, env: dict[str, str]) -> tuple[list[str], Path]:
        # Before the registry fills its argv templates from this environment.
        env.update(settings["environment"])
        arguments, root = original_prepare(definition, stage, env)
        launch["root"] = str(root)
        if settings["fault"]:
            # Only this case's own copied snapshot, after preparation.
            launch["fault"] = make_unreadable(Path(root) / SENTINEL)
        (work / "launch.json").write_text(json.dumps(launch))
        return [*arguments, *settings["arguments"]], root

    def snapshot_bytes(name: str) -> str | None:
        path = Path(launch["root"]) / name
        try:
            return path.read_bytes().hex() if path.is_file() and not path.is_symlink() else None
        except PermissionError:
            return None  # a fault case's unreadable sentinel

    def record(*args: Any, **kwargs: Any) -> Any:
        result = original_run(*args, **kwargs)
        # The runner deletes its copied snapshot after admission. Observe actual
        # bytes in this trusted parent, after CLI exit and before that cleanup.
        observed = {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "files": {name: snapshot_bytes(name) for name in SNAPSHOT_FILES},
        }
        (work / "cli.json").write_text(json.dumps(observed))
        return result

    runner.prepare_shell_adapter = prepare
    runner._run_adapter_process = record
    return int(runner.run_adapter(settings["seat"], settings["stage"]))


def run_cases(name: str, cases: Cases, *, budget_seconds: float = BUDGET_SECONDS) -> int:
    """Run every case, so one failure hides no other; return the gate's exit status."""
    deadline = time.monotonic() + budget_seconds
    results: list[dict[str, Any]] = []
    for label, run in cases:
        result: dict[str, Any] = {"case": label, "passed": True}
        try:
            if time.monotonic() + CASE_TIMEOUT_SECONDS > deadline:
                raise TimeoutError("overall probe budget exhausted before case start")
            run()
        except Exception as exc:
            # Setup, transport and assertion failures are all explicit failures;
            # collecting them must never turn a partially run suite green.
            result = {"case": label, "passed": False, "error": f"{type(exc).__name__}: {exc}"}
        results.append(result)
        print(f"{name}_CASE {json.dumps(result)}", flush=True)
    passed = bool(results) and all(result["passed"] for result in results)
    print(f"{name}_SUMMARY {json.dumps({'cases': len(results), 'passed': passed})}", flush=True)
    return 0 if passed else 1


def main(name: str, profiles: dict[str, Callable[[Path, Path], Cases]]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=tuple(profiles), required=True)
    parser.add_argument("--install-root", type=Path, default=INSTALL_ROOT)
    parser.add_argument("--scratch", type=Path, default=SCRATCH)
    args = parser.parse_args()
    sys.path.insert(0, str(args.install_root / "src"))
    scratch = args.scratch / args.profile
    scratch.mkdir(parents=True, exist_ok=True)
    cases = profiles[args.profile](args.install_root, scratch)
    return run_cases(name, [(f"{args.profile}/{label}", run) for label, run in cases])


if __name__ == "__main__":
    raise SystemExit(drive_adapter(json.loads(sys.argv[1])))
