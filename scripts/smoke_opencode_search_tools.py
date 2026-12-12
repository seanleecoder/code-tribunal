#!/usr/bin/env python3
"""Offline proof of pinned binaries and v2 effective/session permissions.

Actual tool execution, external-path denial and the no-rg failure control live
in smoke_opencode_batch_output.py, against the real server and a stub provider.
"""

from __future__ import annotations

import functools
import json
import os
import shutil
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

# The image layout. These are module constants rather than environment knobs on
# purpose: the probe must measure the shipped paths, and there is no reason for a
# reviewer runtime to carry a way to point it somewhere else. Rebind the attributes
# in-process when exercising the logic outside the image.
FIXED_PATH = "/usr/local/bin:/usr/bin:/bin"
SMOKE_DIR = Path("/smoke")
INSTALL_ROOT = Path("/opt/ai-review")
PROBE_MODEL = "preflight/probe-model"
PROBE_API_KEY = "sk-or-v1-preflight-probe"


def python_path() -> str:
    return str(INSTALL_ROOT / "src")


@functools.cache
def shipped_client() -> ModuleType:
    """The image's own `ai_review.opencode_client`, not a copy of its logic."""
    sys.path.insert(0, python_path())
    from ai_review import opencode_client  # noqa: PLC0415

    return opencode_client


def fail(message: str) -> NoReturn:
    raise SystemExit(f"ERROR: {message}")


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


def _prove_pinned_rg(env: dict[str, str]) -> None:
    decoy = SMOKE_DIR / "decoy-bin"
    decoy.mkdir(parents=True, exist_ok=True)
    decoy_rg = decoy / "rg"
    decoy_rg.write_text("#!/bin/sh\necho decoy\n", encoding="utf-8")
    decoy_rg.chmod(0o755)
    ambient = f"{decoy}:/usr/bin:/bin"
    if shutil.which("rg", path=ambient) != str(decoy_rg):
        fail("negative control failed: decoy rg was not found on the ambient PATH")
    resolved = shutil.which("rg", path=env["PATH"])
    if resolved != "/usr/local/bin/rg":
        fail(
            f"rg resolved to {resolved!r}; expected /usr/local/bin/rg on the "
            "server's fixed trusted PATH"
        )


def _prove_pinned_opencode() -> None:
    """The client must launch the pinned opencode, not a shadowing decoy.

    An ambient-first lookup would let a preceding `opencode` on the runner's PATH
    substitute itself for the pinned binary. Runs the shipped resolver against a
    decoy that WOULD win a plain lookup, which is the negative control.
    """
    decoy_dir = SMOKE_DIR / "decoy-bin"
    decoy_dir.mkdir(parents=True, exist_ok=True)
    decoy = decoy_dir / "opencode"
    decoy.write_text("#!/bin/sh\necho decoy\n", encoding="utf-8")
    decoy.chmod(0o755)
    ambient = f"{decoy_dir}:/usr/bin:/bin"
    if shutil.which("opencode", path=ambient) != str(decoy):
        fail("negative control failed: decoy opencode was not found on the ambient PATH")
    previous = os.environ["PATH"]
    os.environ["PATH"] = ambient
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


def main() -> int:
    os.environ["PATH"] = FIXED_PATH
    env, root = _client_server_env_and_root()
    _prove_pinned_rg(env)
    _prove_pinned_opencode()
    _prove_effective_permissions(env, root)
    print("opencode search-tool preflight smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
