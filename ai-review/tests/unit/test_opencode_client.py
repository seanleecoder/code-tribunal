"""V2 transport behavior, including responses captured from the pinned image."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import pytest
from ai_review import opencode_client as client
from ai_review.canary_repo_read import OPENCODE_OBSERVATION_ENV
from ai_review.schema import AdapterModelError


def answer(text: str = '{"findings":[]}', **extra: object) -> dict[str, object]:
    return {
        "id": "msg_answer",
        "type": "assistant",
        "finish": "stop",
        "time": {"created": 1, "completed": 2},
        "content": [{"type": "text", "text": text}],
        **extra,
    }


def page(*messages: object, cursor: str | None = None) -> dict[str, object]:
    return {"data": list(messages), "cursor": {"next": cursor, "previous": None}}


IDLE = {"id": "msg_idle", "type": "idle", "outcome": "succeeded"}
USER = {"id": "msg_input", "type": "user"}


@pytest.mark.parametrize(
    "name,stage,accepted",
    [
        ("review-success", "review", True),
        ("critique-success", "critique", True),
        ("review-malformed", "review", False),
        ("review-ambiguous", "review", False),
        ("review-empty", "review", False),
        ("review-reasoning-only", "review", False),
        ("review-provider-error", "review", False),
    ],
)
def test_captured_v2_image_message_pages(name: str, stage: str, accepted: bool) -> None:
    fixture = Path(__file__).parents[1] / "fixtures" / "opencode" / f"{name}.json"
    captured = json.loads(fixture.read_text())
    with mock.patch.object(client, "_request_json", return_value=captured["page"]):
        if accepted:
            result, _parts = client._session_answer(
                "http://127.0.0.1:1/",
                "captured",
                captured["prompt_id"],
                password="private",
                stage=stage,
            )
            assert result["findings" if stage == "review" else "critiques"]
        else:
            with pytest.raises(client.OpenCodeClientError):
                client._session_answer(
                    "http://127.0.0.1:1/",
                    "captured",
                    captured["prompt_id"],
                    password="private",
                    stage=stage,
                )


@pytest.mark.parametrize(
    "text",
    ['{"findings":[]}', '```json\n{"findings":[]}\n```', 'Here is the answer.\n{"findings":[]}'],
)
def test_final_answer_uses_shared_text_extractor(text: str) -> None:
    assert client._normalize_message(answer(text), stage="review") == {"findings": []}


@pytest.mark.parametrize(
    "text",
    [
        '{"findings":[]} {"findings":[{"title":"extra"}]}',
        '{"outer":{"findings":[]} BROKEN',
        '{"bad": nope} {"findings":[]}',
        '{"findings":[],"findings":[{}]}',
        "No answer",
    ],
)
def test_ambiguous_or_invalid_final_answer_is_refused(text: str) -> None:
    with pytest.raises(client.OpenCodeClientError, match="not one complete reviewer JSON root"):
        client._normalize_message(answer(text), stage="review")


@pytest.mark.parametrize("stage", ["review", "critique"])
def test_invalid_answer_diagnostic_redacts_before_bounding(stage: str) -> None:
    secret = "sk-or-v1-" + "a" * 80
    text = "Malformed answer " + "x" * 465 + " " + secret + " " + "y" * 800 + "END_OF_ANSWER"
    with (
        mock.patch.object(
            client, "run", side_effect=lambda: client._normalize_message(answer(text), stage=stage)
        ),
        contextlib.redirect_stdout(io.StringIO()) as output,
        contextlib.redirect_stderr(io.StringIO()) as errors,
    ):
        assert client.main() == 1
    assert not output.getvalue()
    diagnostic = errors.getvalue()
    assert "not one complete reviewer JSON root" in diagnostic
    preview = diagnostic.split("text_preview=", 1)[1].rstrip("\n")
    assert "Malformed answer" in preview
    assert "[REDACTED]" in preview
    assert secret[:12] not in diagnostic
    assert "END_OF_ANSWER" not in diagnostic
    assert preview.endswith("...[truncated]")
    assert len(preview) <= 514


@pytest.mark.parametrize(
    "content",
    [
        [],
        [{"type": "reasoning", "text": '{"findings":[]}'}],
        [{"type": "tool", "input": {"findings": []}}],
    ],
)
def test_reasoning_and_tool_output_are_never_answers(content: list[object]) -> None:
    with pytest.raises(client.OpenCodeClientError, match="no answer text"):
        client._normalize_message(answer(content=content), stage="review")


@pytest.mark.parametrize(
    "fields",
    [
        {"finish": "length"},
        {"finish": "error"},
        {"time": {"created": 1}},
        {"type": "user"},
        {"error": {"type": "RateLimitError"}},
    ],
)
def test_failed_or_incomplete_assistant_is_refused(fields: dict[str, object]) -> None:
    with pytest.raises(client.OpenCodeClientError):
        client._normalize_message(answer(**fields), stage="review")


def test_critique_final_text() -> None:
    assert client._normalize_message(answer('{"critiques":[]}'), stage="critique") == {
        "critiques": []
    }


def test_answer_is_bound_to_our_prompt_across_descending_pages() -> None:
    with mock.patch.object(
        client,
        "_request_json",
        side_effect=[
            page(IDLE, answer(), cursor="older"),
            page(USER),
        ],
    ) as request:
        assert client._session_answer(
            "http://127.0.0.1:1/", "ses_test", "msg_input", password="private", stage="review"
        )[0] == {"findings": []}
    assert request.call_args_list[0].args[2].endswith("message?order=desc")
    assert request.call_args_list[1].args[2].endswith("message?cursor=older")


@pytest.mark.parametrize(
    "messages",
    [
        [dict(IDLE, outcome="failed"), answer(), USER],
        [dict(IDLE, outcome="interrupted"), answer(), USER],
        [dict(IDLE, error={"type": "ProviderError"}), answer(), USER],
        [IDLE, answer(), dict(USER, id="msg_other")],
        [answer(), USER],
        [answer(), IDLE, USER],
        [IDLE, USER],
        [IDLE, answer()],
        [IDLE, answer("invalid final text"), answer(), USER],
        [IDLE, answer(error={"type": "Error"}), answer(), USER],
    ],
)
def test_history_cannot_salvage_an_older_answer(messages: list[object]) -> None:
    with (
        mock.patch.object(client, "_request_json", return_value=page(*messages)),
        pytest.raises(client.OpenCodeClientError),
    ):
        client._session_answer(
            "http://127.0.0.1:1/", "ses_test", "msg_input", password="private", stage="review"
        )


def test_repeated_pagination_cursor_is_refused() -> None:
    with (
        mock.patch.object(client, "_request_json", return_value=page(cursor="same")),
        pytest.raises(client.OpenCodeClientError, match="absent from message history"),
    ):
        client._session_answer(
            "http://127.0.0.1:1/", "ses_test", "msg_input", password="private", stage="review"
        )


@pytest.mark.parametrize("stage", ["review", "critique"])
def test_successful_continuation_can_follow_an_errored_assistant(stage: str) -> None:
    batch = {"findings" if stage == "review" else "critiques": []}
    with mock.patch.object(
        client,
        "_request_json",
        side_effect=[
            page(IDLE, answer(json.dumps(batch)), cursor="older"),
            page(
                {"type": "synthetic", "text": "Continue after interrupted stream"},
                answer(
                    "interrupted output",
                    id="msg_failed",
                    finish="error",
                    error={"type": "TransportError"},
                ),
                USER,
            ),
        ],
    ):
        assert (
            client._session_answer(
                "http://127.0.0.1:1/", "ses_test", "msg_input", password="private", stage=stage
            )[0]
            == batch
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://evil.test:1",
        "https://127.0.0.1:1",
        "http://127.0.0.1:0",
        "http://user@127.0.0.1:1",
        "http://127.0.0.1:1/api",
        "http://127.0.0.1:1?x=1",
    ],
)
def test_startup_url_must_identify_only_loopback(url: str) -> None:
    with pytest.raises(client.OpenCodeClientError, match="private loopback"):
        client._startup_url(json.dumps({"url": url}))


def test_startup_ignores_non_address_output() -> None:
    assert client._startup_url("banner") is None
    assert client._startup_url('{"url":"http://127.0.0.1:41234"}') == "http://127.0.0.1:41234/"


def test_http_wait_accepts_no_content_and_authenticates() -> None:
    response = mock.MagicMock()
    response.__enter__.return_value = response
    response.status = 204
    response.read.return_value = b""
    with mock.patch.object(client, "urlopen", return_value=response) as opening:
        assert (
            client._request_json(
                "http://127.0.0.1:1/", "POST", "api/wait", password="private", timeout=1.0
            )
            == {}
        )
    request = opening.call_args.args[0]
    assert request.get_header("Authorization") == "Basic " + client._basic_token("private")
    assert request.get_header("X-opencode-directory") is None


def test_http_failure_masks_password_and_basic_value() -> None:
    password = "raw-private-password"
    error = HTTPError(
        "http://127.0.0.1:1/",
        500,
        "failure",
        {},
        io.BytesIO((password + " " + client._basic_token(password)).encode()),
    )
    with (
        mock.patch.object(client, "urlopen", side_effect=error),
        pytest.raises(client.OpenCodeClientError) as caught,
    ):
        client._request_json(
            "http://127.0.0.1:1/", "POST", "api/session", password=password, timeout=1.0
        )
    assert password not in str(caught.value)
    assert client._basic_token(password) not in str(caught.value)
    assert "HTTP 500" in str(caught.value)


def test_log_masks_credentials_and_sticks_after_tail_eviction() -> None:
    password = "raw-private-password"
    log = client._ServerLog(password=password)
    log.append("INFO downloading ripgrep " + password + " " + client._basic_token(password))
    for index in range(200):
        log.append(f"INFO ordinary line {index}")
    assert "ripgrep" not in log.tail(80)
    with pytest.raises(client.OpenCodeClientError, match="downloaded ripgrep") as caught:
        client._assert_no_ripgrep_fetch(log)
    assert password not in str(caught.value)
    assert client._basic_token(password) not in str(caught.value)


def test_pinned_binary_resolution_rejects_ambient_substitution(tmp_path: Path) -> None:
    trusted, ambient = tmp_path / "trusted", tmp_path / "ambient"
    trusted.mkdir()
    ambient.mkdir()
    for root in (trusted, ambient):
        (root / "opencode").write_text("#!/bin/sh\nexit 0\n")
        (root / "opencode").chmod(0o755)
    evidence = tmp_path / "install"
    with (
        mock.patch.object(client, "_TRUSTED_BIN", trusted),
        mock.patch.object(client, "_PINNED_OPENCODE_EVIDENCE", evidence),
        mock.patch.dict(os.environ, {"PATH": str(ambient)}),
    ):
        assert client._resolve_opencode_executable() == str(trusted / "opencode")
        (trusted / "opencode").unlink()
        assert client._resolve_opencode_executable() == str(ambient / "opencode")
        evidence.mkdir()
        with pytest.raises(client.OpenCodeClientError, match="refusing to run an ambient one"):
            client._resolve_opencode_executable()


def test_environment_drops_all_ambient_runtime_controls(tmp_path: Path) -> None:
    with mock.patch.dict(
        os.environ,
        {
            "TMPDIR": "/hostile",
            "OPENCODE_PASSWORD": "host-secret",
            "OPENCODE_CONFIG": "/evil",
            "HTTP_PROXY": "http://evil",
            "OPENCODE_SIMULATE": "1",
        },
        clear=True,
    ):
        env = client._server_env(tmp_path, api_key="selected-key", config={})
    assert env["OPENCODE_PASSWORD"] != "host-secret"
    assert env["TMPDIR"] == str(tmp_path / "opencode-tmp")
    assert env["OPENCODE_CONFIG_PROJECT_DISABLE"] == "1"
    assert env["OPENCODE_DISABLE_FFF"] == "1"
    assert env["OPENCODE_PRINT_LOGS"] == "1"
    assert env["OPENCODE_LOG_LEVEL"] == "INFO"
    for name in ("OPENCODE_CONFIG", "HTTP_PROXY", "OPENCODE_SIMULATE"):
        assert name not in env


@pytest.mark.parametrize("effort", [None, *client.EFFORT_LEVELS])
def test_native_config_keeps_endpoint_and_effort(tmp_path: Path, effort: str | None) -> None:
    config = client._opencode_config("google/test", effort)
    provider = config["providers"]["openrouter"]
    assert provider["settings"]["baseURL"] == "https://openrouter.ai/api/v1"
    assert provider["settings"]["apiKey"] == "{env:OPENROUTER_API_KEY}"
    assert config["permissions"][0] == {"action": "*", "resource": "*", "effect": "deny"}
    assert config["permissions"][-1]["action"] == "external_directory"
    if effort:
        assert provider["models"]["google/test"]["variants"][0]["settings"] == {
            "reasoning": {"effort": effort}
        }
        assert config["agents"]["ai-reviewer"]["model"].endswith("#" + effort)
    else:
        assert "variants" not in provider["models"]["google/test"]
    assert config["warming"] is False
    assert config["update"] == "disable"


def fake_process(stdout: str, stderr: str = "") -> mock.Mock:
    process = mock.Mock()
    process.pid = 42
    process.poll.return_value = None
    process.stdout, process.stderr = io.StringIO(stdout), io.StringIO(stderr)
    process.stdin = io.StringIO()
    return process


@pytest.mark.parametrize("problem", ["missing", "broken", "non-executable", "shadowed"])
def test_image_rejects_unusable_rg_before_start(tmp_path: Path, problem: str) -> None:
    trusted = tmp_path / "bin"
    trusted.mkdir()
    vendor = tmp_path / "codex-rg"
    if problem != "missing":
        (trusted / "rg").symlink_to(vendor)
    if problem != "broken":
        vendor.touch(mode=0o644 if problem == "non-executable" else 0o755)
    path = str(trusted)
    if problem == "shadowed":
        (tmp_path / "rg").touch(mode=0o755)
        path = os.pathsep.join([str(tmp_path), path])
    with (
        mock.patch.object(client, "_TRUSTED_BIN", trusted),
        mock.patch.object(client, "_PINNED_OPENCODE_EVIDENCE", tmp_path),
        mock.patch.object(client.subprocess, "Popen") as popen,
        pytest.raises(
            client.OpenCodeClientError, match="expected executable .*rg on the OpenCode server PATH"
        ),
    ):
        client._start_server(tmp_path, "/pinned", {"PATH": path}, client._ServerLog())
    popen.assert_not_called()


@pytest.mark.parametrize("packaged", [False, True])
def test_stdio_startup_and_log_drain(tmp_path: Path, packaged: bool) -> None:
    evidence = tmp_path / "install"
    if packaged:
        evidence.mkdir()
        (evidence / "rg").touch(mode=0o755)
        (tmp_path / "rg").symlink_to(evidence / "rg")
    env = {"OPENCODE_PASSWORD": "private", "PATH": str(tmp_path)}
    process = fake_process(
        '{"url":"http://127.0.0.1:41234"}\n', "INFO downloading ripgrep\n" + "INFO later\n" * 200
    )
    with (
        mock.patch.object(client, "_TRUSTED_BIN", tmp_path),
        mock.patch.object(client, "_PINNED_OPENCODE_EVIDENCE", evidence),
        mock.patch.object(client.subprocess, "Popen", return_value=process) as popen,
        mock.patch.object(client, "_request_json", return_value={"version": "2.2.5", "pid": 42}),
    ):
        logs = client._ServerLog()
        started, url, threads = client._start_server(tmp_path, "/pinned/opencode", env, logs)
        client._stop_server(started, threads)
    assert url == "http://127.0.0.1:41234/"
    assert popen.call_args.args[0] == [
        "/pinned/opencode",
        "serve",
        "--stdio",
        "--hostname",
        "127.0.0.1",
        "--port",
        "0",
    ]
    assert process.stdin.closed
    assert all(not thread.is_alive() for thread in threads)
    assert logs.ripgrep_fetch == "INFO downloading ripgrep"


def test_startup_failure_drains_diagnostics_and_cleans_up(tmp_path: Path) -> None:
    process = fake_process("", "failed to bind port\n")
    process.poll.return_value = 1
    logs = client._ServerLog()
    with (
        mock.patch.object(client.subprocess, "Popen", return_value=process),
        pytest.raises(client.OpenCodeClientError, match="exited before readiness"),
    ):
        client._start_server(tmp_path, "/pinned", {"OPENCODE_PASSWORD": "private"}, logs)
    assert "failed to bind port" in client._server_log_detail(logs)
    assert process.stdin.closed


def test_shutdown_escalates_and_joins_both_drains() -> None:
    process = fake_process("")
    process.wait.side_effect = [
        subprocess.TimeoutExpired("opencode", 5),
        subprocess.TimeoutExpired("opencode", 5),
        0,
    ]
    threads = (mock.Mock(), mock.Mock())
    client._stop_server(process, threads)
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    for thread in threads:
        thread.join.assert_called_once()


@pytest.mark.parametrize("stage", ["review", "critique"])
def test_run_binds_prompt_and_keeps_root_under_isolated_home(tmp_path: Path, stage: str) -> None:
    snapshot = tmp_path / "inputs" / "repo_snapshot"
    snapshot.mkdir(parents=True)
    (snapshot / "reviewed.py").write_text("value = 1\n")
    prompt = tmp_path / "prompt"
    prompt.write_text("trusted stage prompt")
    env = {
        "AI_REVIEW_STAGE": stage,
        "PATH": os.environ.get("PATH", ""),
        "AI_REVIEW_MODEL": "google/test",
        "AI_REVIEW_RENDERED_PROMPT": str(prompt),
        "OPENROUTER_API_KEY": "selected-key",
        "AI_REVIEW_INPUT_DIR": str(tmp_path / "inputs"),
        "AI_REVIEW_OUTPUT_DIR": str(tmp_path / "out"),
    }
    stale_root = (
        tmp_path / "out" / ".tmp" / "opencode-home" / f"opencode-{stage}-root.{os.getpid()}"
    )
    stale_root.mkdir(parents=True)
    (stale_root / "stale.py").write_text("left behind by a killed run")
    roots = []
    process = fake_process("")

    def start(root: Path, _executable: str, _env: dict[str, str], _log: object) -> tuple:
        roots.append(root)
        assert root.parent.name == "opencode-home"
        assert not (root / "stale.py").exists()
        assert (root / "reviewed.py").exists() == (stage == "review")
        return process, "http://127.0.0.1:1/", ()

    responses = [
        {"data": {"id": "ses_test"}},
        {"data": {"id": "msg_input", "sessionID": "ses_test"}},
        {},
        page(
            IDLE, answer(json.dumps({"findings" if stage == "review" else "critiques": []})), USER
        ),
    ]
    with (
        mock.patch.dict(os.environ, env, clear=True),
        mock.patch.object(client, "_resolve_opencode_executable", return_value="/pinned"),
        mock.patch.object(client, "_start_server", side_effect=start),
        mock.patch.object(client, "_request_json", side_effect=responses) as request,
        contextlib.redirect_stdout(io.StringIO()) as output,
        contextlib.redirect_stderr(io.StringIO()) as errors,
    ):
        assert client.run() == 0
    assert not roots[0].exists()
    assert request.call_args_list[0].kwargs["body"]["location"]["directory"] == str(roots[0])
    assert request.call_args_list[1].kwargs["body"] == {"text": "trusted stage prompt"}
    assert "parsed final answer text" in errors.getvalue()
    assert json.loads(output.getvalue()) == {"findings" if stage == "review" else "critiques": []}


def test_workspace_move_failure_cleans_staging_and_reports_error(tmp_path: Path) -> None:
    prompt = tmp_path / "prompt"
    prompt.write_text("trusted prompt")
    staging = tmp_path / "stage"
    staging.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "AI_REVIEW_STAGE": "critique",
        "AI_REVIEW_MODEL": "google/test",
        "AI_REVIEW_RENDERED_PROMPT": str(prompt),
        "OPENROUTER_API_KEY": "selected-key",
    }
    with (
        mock.patch.dict(os.environ, env, clear=True),
        mock.patch.object(client, "_resolve_opencode_executable", return_value="/pinned"),
        mock.patch.object(client, "prepare_workspace", return_value=(tmp_path, staging)),
        mock.patch.object(
            client, "_server_env", return_value={"HOME": str(home), "OPENCODE_PASSWORD": "private"}
        ),
        mock.patch.object(Path, "rename", side_effect=OSError("move failed")),
        mock.patch.object(client, "_start_server") as start,
        pytest.raises(client.OpenCodeClientError, match="move failed"),
    ):
        client.run()
    start.assert_not_called()
    assert not staging.exists()
    assert not (home / staging.name).exists()


def test_readiness_timeout_closes_stdin_and_joins_drainers(tmp_path: Path) -> None:
    process = fake_process("banner\n")
    with (
        mock.patch.object(client.subprocess, "Popen", return_value=process),
        mock.patch.object(client, "_SERVER_START_TIMEOUT_SECONDS", 0.02),
        pytest.raises(client.OpenCodeClientError, match="did not become ready"),
    ):
        client._start_server(
            tmp_path, "/pinned", {"OPENCODE_PASSWORD": "private"}, client._ServerLog()
        )
    assert process.stdin.closed
    assert process.stdout.closed
    assert process.stderr.closed


def test_api_failure_reports_post_shutdown_logs_and_cleans_root(tmp_path: Path) -> None:
    snapshot = tmp_path / "inputs" / "repo_snapshot"
    snapshot.mkdir(parents=True)
    prompt = tmp_path / "prompt"
    prompt.write_text("trusted prompt")
    env = {
        "AI_REVIEW_STAGE": "review",
        "PATH": os.environ.get("PATH", ""),
        "AI_REVIEW_MODEL": "google/test",
        "AI_REVIEW_RENDERED_PROMPT": str(prompt),
        "OPENROUTER_API_KEY": "selected-key",
        "AI_REVIEW_INPUT_DIR": str(tmp_path / "inputs"),
        "AI_REVIEW_OUTPUT_DIR": str(tmp_path / "out"),
    }
    logs: list[object] = []
    roots = []

    def start(root: Path, _executable: str, _env: dict[str, str], log: object) -> tuple:
        roots.append(root)
        logs.append(log)
        return fake_process(""), "http://127.0.0.1:1/", ()

    def stop(*_args: object) -> None:
        logs[0].append("level=ERROR ref=error-test cause=provider-failure")

    with (
        mock.patch.dict(os.environ, env, clear=True),
        mock.patch.object(client, "_resolve_opencode_executable", return_value="/pinned"),
        mock.patch.object(client, "_start_server", side_effect=start),
        mock.patch.object(client, "_stop_server", side_effect=stop),
        mock.patch.object(
            client, "_request_json", side_effect=client.OpenCodeClientError("HTTP 500")
        ),
        contextlib.redirect_stdout(io.StringIO()) as output,
        contextlib.redirect_stderr(io.StringIO()) as errors,
    ):
        assert client.main() == 1
    assert not roots[0].exists()
    assert not output.getvalue()
    assert "HTTP 500" in errors.getvalue()
    assert "cause=provider-failure" in errors.getvalue()


def test_isolated_git_root_cannot_discover_ancestor_checkout(tmp_path: Path) -> None:
    git = shutil.which("git")
    assert git is not None
    parent = tmp_path / "outer"
    parent.mkdir()
    subprocess.run([git, "init", "--quiet", "--template=", str(parent)], check=True)
    root = parent / "out" / "home" / "snapshot"
    root.mkdir(parents=True)
    env = client._server_env(root.parent, api_key="selected-key", config={})
    client._initialize_git_root(root, env)
    # Git itself is the oracle: an enclosing real checkout must not own this root.
    result = subprocess.run(
        [git, "-C", str(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(result.stdout.strip()) == root
    assert not (root / ".git" / "hooks").exists()
    assert "[remote" not in (root / ".git" / "config").read_text()


def test_git_initialization_receives_no_model_or_server_credentials(tmp_path: Path) -> None:
    env = client._server_env(tmp_path, api_key="selected-key", config={})
    with (
        mock.patch.object(client.shutil, "which", return_value="/usr/bin/git"),
        mock.patch.object(
            client.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")
        ) as run,
    ):
        client._initialize_git_root(tmp_path, env)
    forwarded = run.call_args.kwargs["env"]
    assert "OPENROUTER_API_KEY" not in forwarded
    assert "OPENCODE_PASSWORD" not in forwarded
    assert forwarded["GIT_CONFIG_GLOBAL"] == os.devnull
    assert "--template=" in run.call_args.args[0]


# SPEC-69: repository tool parts are admitted before the answer. The error
# shapes are the pinned server's own, captured by the image gate.
def tool(status: str, *, name: str = "grep", call: str = "call_1", **state: object) -> dict:
    return {"type": "tool", "id": call, "name": name, "state": {"status": status, **state}}


RG_FAILED = {"type": "unknown", "message": "ripgrep execution failed"}
SCOPE_REFUSED = {"type": "permission.rejected", "message": "Permission denied: external_directory"}
MISSING_FILE = {"type": "tool.execution", "message": "File not found: missing.py"}
MISSING_SEARCH_PATH = {"type": "tool.execution", "message": "Search path does not exist: missing"}


def calls(*parts: dict, message: str = "msg_calls") -> dict:
    return {"id": message, "type": "assistant", "finish": "tool-calls", "content": list(parts)}


def admit(*pages: dict) -> dict:
    with mock.patch.object(client, "_request_json", side_effect=list(pages)):
        return client._session_answer(
            "http://127.0.0.1:1/", "ses_test", "msg_input", password="private", stage="review"
        )[0]


@pytest.mark.parametrize(
    "parts",
    [
        [tool("completed", content=[{"type": "text", "text": "Found 1 matches"}])],
        [tool("error", name="read", error=SCOPE_REFUSED)],
        [tool("error", name="read", error=MISSING_FILE)],
        [tool("error", error=MISSING_SEARCH_PATH)],
        [tool("error", name="glob", error=MISSING_SEARCH_PATH)],
        [tool("error", error=RG_FAILED), tool("completed", name="read", call="call_2")],
        # Not a repository tool: the server already refuses it.
        [tool("error", name="edit", error={"type": "tool.execution", "message": "No tool"})],
        [],
    ],
    ids=[
        "completed",
        "scope-refusal",
        "missing-file",
        "missing-grep-path",
        "missing-glob-path",
        "recovered",
        "non-repository",
        "tool-free",
    ],
)
def test_healthy_or_benign_repository_tool_runs_are_admitted(parts: list[dict]) -> None:
    assert admit(page(IDLE, answer(), calls(*parts), USER)) == {"findings": []}


@pytest.mark.parametrize(
    "part",
    [
        tool("error", error=RG_FAILED),
        tool(
            "error",
            name="read",
            error={"type": "permission.rejected", "message": "Permission denied: read"},
        ),
        tool(
            "error", name="glob", error={"type": "unknown", "message": "EACCES: permission denied"}
        ),
        tool("error", name="read"),
        tool("running", name="read"),
        # Same error type as a missing file, but not a lookup: never benign.
        tool("error", name="read", error={"type": "tool.execution", "message": "Read crashed"}),
    ],
    ids=[
        "rg-failed",
        "in-root-denial",
        "unrecognized",
        "no-error-detail",
        "unresolved",
        "other-execution-error",
    ],
)
def test_a_run_whose_repository_tools_all_failed_is_unusable(part: dict) -> None:
    with pytest.raises(AdapterModelError, match="OpenCode repository-tool attempts all failed"):
        admit(page(IDLE, answer(), calls(part), USER))


@pytest.mark.parametrize("name", ["read", "grep", "glob"])
def test_an_unreadable_directory_stays_unusable(name: str) -> None:
    # The pinned 2.4.2 reports an unreadable path as `Unable to read`, not missing.
    unreadable = {"type": "tool.execution", "message": "Unable to read /r/locked"}
    with pytest.raises(AdapterModelError, match="OpenCode repository-tool attempts all failed"):
        admit(page(IDLE, answer(), calls(tool("error", name=name, error=unreadable)), USER))


def test_a_failure_on_an_older_page_than_the_answer_is_counted() -> None:
    with pytest.raises(AdapterModelError, match="all failed"):
        admit(
            page(IDLE, answer(), cursor="older"),
            page(calls(tool("error", error=RG_FAILED)), USER),
        )


def test_tool_parts_without_ids_are_counted_separately() -> None:
    # Keyed by (message id, None), the failed part would hide the completed one.
    failed, completed = tool("error", error=RG_FAILED), tool("completed", name="read")
    for part in (failed, completed):
        del part["id"]
    assert admit(page(IDLE, answer(), calls(failed, completed), USER)) == {"findings": []}
    with pytest.raises(AdapterModelError, match="all failed"):
        admit(page(IDLE, answer(), calls(failed), USER))


def test_tool_parts_inside_the_final_answer_message_are_counted() -> None:
    final = answer(
        content=[tool("error", error=RG_FAILED), {"type": "text", "text": '{"findings":[]}'}]
    )
    with pytest.raises(AdapterModelError, match="all failed"):
        admit(page(IDLE, final, USER))


def run_canary_review(tmp_path: Path, part: dict) -> list[dict]:
    """Run one canary review whose history holds ``part``; return the server envs."""
    (tmp_path / "inputs" / "repo_snapshot").mkdir(parents=True)
    prompt = tmp_path / "prompt"
    prompt.write_text("trusted stage prompt")
    (tmp_path / "observation").write_text("")
    server_envs = []

    def start(_root, _executable, env, _log):
        server_envs.append(env)
        return fake_process(""), "http://127.0.0.1:1/", ()

    responses = [
        {"data": {"id": "ses_test"}},
        {"data": {"id": "msg_input", "sessionID": "ses_test"}},
        {},
        page(IDLE, answer(), calls(part), USER),
    ]
    env = {
        "AI_REVIEW_STAGE": "review",
        "PATH": os.environ.get("PATH", ""),
        "AI_REVIEW_MODEL": "google/test",
        "AI_REVIEW_RENDERED_PROMPT": str(prompt),
        "OPENROUTER_API_KEY": "selected-key",
        "AI_REVIEW_INPUT_DIR": str(tmp_path / "inputs"),
        "AI_REVIEW_OUTPUT_DIR": str(tmp_path / "out"),
        OPENCODE_OBSERVATION_ENV: str(tmp_path / "observation"),
    }
    with (
        mock.patch.dict(os.environ, env, clear=True),
        mock.patch.object(client, "_resolve_opencode_executable", return_value="/pinned"),
        mock.patch.object(client, "_start_server", side_effect=start),
        mock.patch.object(client, "_request_json", side_effect=responses),
        contextlib.redirect_stdout(io.StringIO()),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        assert client.run() == 0
    return server_envs


@pytest.mark.parametrize("observed", [True, False])
def test_a_canary_review_reports_its_fixture_read_only_after_success(
    tmp_path: Path, observed: bool
) -> None:
    read = tool(
        "completed",
        name="read",
        input={"path": "src/access.py" if observed else "src/other.py"},
        content=[{"type": "text", "text": "Read file src/access.py\n1: def is_allowed():"}],
    )
    server_envs = run_canary_review(tmp_path, read)
    assert (tmp_path / "observation").read_text() == ("true" if observed else "false")
    # The scratch path is the runner's channel to this trusted client only.
    assert OPENCODE_OBSERVATION_ENV not in server_envs[0]


def test_a_failed_canary_review_reports_nothing(tmp_path: Path) -> None:
    with pytest.raises(client.OpenCodeClientError, match="all failed"):
        run_canary_review(tmp_path, tool("error", error=RG_FAILED))
    assert (tmp_path / "observation").read_text() == ""
