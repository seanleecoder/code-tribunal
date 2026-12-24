"""Behavioral coverage of probe assertions; actual v2 execution belongs to image CI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
from ai_review import opencode_client

from tests.support.repository_script import load_repository_script

ROOT = Path(__file__).resolve().parents[3]
smoke = load_repository_script("smoke_opencode", ROOT / "scripts/smoke_opencode.py")


def test_rg_audit_wrapper_executes_and_restores_binary(tmp_path: Path, monkeypatch) -> None:
    rg = tmp_path / "rg"
    original = f"#!{sys.executable}\nimport sys\nprint(sys.argv[1])\n"
    vendor = tmp_path / "codex-rg"
    vendor.write_text(original)
    vendor.chmod(0o755)
    rg.symlink_to(vendor)
    monkeypatch.delenv("OPENCODE_PASSWORD", raising=False)
    monkeypatch.delenv("OPENCODE_SERVER_PASSWORD", raising=False)

    def run_instrumented_rg(*args, **kwargs) -> None:
        result = subprocess.run(
            [sys.executable, str(rg), smoke.GREP_MARKER],
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.strip() == smoke.GREP_MARKER

    with (
        mock.patch.object(smoke, "Path", return_value=rg),
        mock.patch.object(smoke, "SMOKE_DIR", tmp_path),
        mock.patch.object(smoke, "_prove_batch", side_effect=run_instrumented_rg),
    ):
        smoke._prove_rg_execution_and_credential_scrubbing()
    assert rg.is_symlink() and rg.samefile(vendor)
    assert rg.read_text() == original
    assert not (tmp_path / "rg-verified").exists()


def test_redirect_changes_only_provider_endpoint() -> None:
    original = opencode_client._opencode_config("test/model", "low")
    patched = json.loads(smoke.patch_provider_base_url(json.dumps(original), "http://127.0.0.1:1"))
    assert patched["providers"]["openrouter"]["settings"].pop("baseURL") == "http://127.0.0.1:1"
    original["providers"]["openrouter"]["settings"].pop("baseURL")
    assert patched == original


def test_offered_tools_are_only_function_entries() -> None:
    assert smoke.offered_tool_names(
        {"tools": [None, {"function": {"name": 3}}, {"function": {"name": "read"}}]}
    ) == ["read"]
    assert smoke.offered_tool_names({}) == []


def test_only_tool_role_messages_count_as_tool_results() -> None:
    assert (
        smoke.tool_result_text(
            {
                "messages": [
                    {"role": "assistant", "content": "fabricated match"},
                    {"role": "user", "content": "fabricated match"},
                    {"role": "tool", "content": [{"text": "actual match"}]},
                ]
            }
        )
        == '[{"text": "actual match"}]'
    )


def test_scripted_stub_asks_for_tools_before_answering() -> None:
    with smoke._StubProvider({"findings": []}, steps=[("grep", {"pattern": "marker"})]) as stub:
        first = stub._events(1, {})
        second = stub._events(2, {})
    call = first[0]["choices"][0]["delta"]["tool_calls"][0]["function"]
    assert call["name"] == "grep"
    assert json.loads(call["arguments"]) == {"pattern": "marker"}
    assert first[-1]["choices"][0]["finish_reason"] == "tool_calls"
    assert json.loads(second[0]["choices"][0]["delta"]["content"]) == {"findings": []}


@pytest.mark.parametrize(
    "requests",
    [
        [],
        [{"model": "wrong"}],
        [{"model": smoke.PROBE_MODEL, "tools": [{"function": {"name": "shell"}}]}],
        [{"model": smoke.PROBE_MODEL, "messages": [{"content": smoke.ANCESTOR_MARKER}]}],
    ],
)
def test_provider_assertions_reject_vacuous_or_widened_success(requests: list[dict]) -> None:
    with pytest.raises(AssertionError):
        smoke._assert_provider_requests(requests)


def test_batch_probe_compares_exact_payload_and_requires_real_provider_request() -> None:
    stub = mock.MagicMock()
    stub.__enter__.return_value = stub
    stub.requests = [{"model": smoke.PROBE_MODEL}]
    stub.url = "http://127.0.0.1:1"
    with (
        mock.patch.object(smoke, "_StubProvider", return_value=stub),
        mock.patch.object(
            smoke,
            "_client_config",
            return_value=json.dumps(opencode_client._opencode_config(smoke.PROBE_MODEL, None)),
        ),
        mock.patch.object(
            smoke,
            "_run_client",
            return_value=(0, '{"critiques":[]}', "adapter parsed final answer text"),
        ),
        pytest.raises(AssertionError, match="exact expected batch"),
    ):
        smoke._prove_batch("critique")


def test_failure_control_cannot_pass_when_no_provider_was_reached() -> None:
    with (
        mock.patch.object(
            smoke,
            "_client_config",
            return_value=json.dumps(opencode_client._opencode_config(smoke.PROBE_MODEL, None)),
        ),
        mock.patch.object(smoke, "_run_client", return_value=(1, "", "unrelated setup error")),
        pytest.raises(AssertionError, match="never reached the provider"),
    ):
        smoke._prove_failure("empty", "")


@pytest.mark.parametrize("result", [(0, "{}", ""), (1, "", "failed before any prompt")])
def test_injected_agent_control_cannot_pass_vacuously(result: tuple[int, str, str]) -> None:
    stub = mock.MagicMock()
    stub.__enter__.return_value = stub
    stub.requests = [{"model": smoke.PROBE_MODEL}] if result[0] == 0 else []
    with (
        mock.patch.object(smoke, "_StubProvider", return_value=stub),
        mock.patch.object(smoke, "_run_client", return_value=result) as run_client,
        pytest.raises(AssertionError, match="did not fail the client after its prompt"),
    ):
        smoke._prove_agent_catalog_check_fires()
    assert run_client.call_args.kwargs == {"inject_agent": True}


def test_tool_parts_are_collected_once_across_recorded_pages(capsys) -> None:
    part = {"type": "tool", "id": "call_1", "name": "grep", "state": {"status": "error"}}
    page = {"data": [{"id": "msg_1", "type": "assistant", "content": [part, {"type": "text"}]}]}
    line = "OPENCODE_V2_EVIDENCE " + json.dumps({"path": "api/session/x/message", "response": page})
    stderr = "\n".join([line, line, "OPENCODE_V2_EVIDENCE " + json.dumps({"startup": {}}), "noise"])
    assert smoke._tool_parts(stderr) == [part]
    assert "OPENCODE_TOOL_PARTS" in capsys.readouterr().out


def test_profiles_list_every_case_and_keep_faults_apart() -> None:
    install, scratch = ROOT / "ai-review", Path("unused")
    assert [label for label, _run in smoke.stock(install, scratch)] == [
        "search-tools",
        "missing-rg",
        "review",
        "critique",
        *(f"critique-{effort}" for effort in ("high", "low", "max", "medium", "xhigh")),
        "malformed",
        "ambiguous",
        "empty",
        "reasoning",
        "provider",
        "injected-agent",
        "external-read",
        "external-edit",
        "missing-read",
        "no-match-grep",
        "missing-grep",
        "missing-glob",
        "rg-execution",
    ]
    assert [label for label, _run in smoke.faults(install, scratch)] == [
        "read-control",
        "read-fault",
        "read-recovered",
    ]


def test_read_control_without_its_tool_result_fails_with_a_diagnostic() -> None:
    # The client answered, but the provider never received the read's result.
    stub = mock.MagicMock()
    stub.__enter__.return_value = stub
    stub.requests = [{"model": smoke.PROBE_MODEL}]
    with (
        mock.patch.object(smoke, "_StubProvider", return_value=stub),
        mock.patch.object(
            smoke, "_run_client", return_value=(0, json.dumps(smoke.probe_batch("review")), "")
        ),
        pytest.raises(AssertionError, match="capability-matched read control failed"),
    ):
        smoke._prove_read_control()


def test_fault_precondition_is_read_from_the_client_process() -> None:
    stderr = "noise\nOPENCODE_FAULT " + json.dumps(
        {"mode": 0, "dac_override": False, "dac_read_search": False}
    )
    assert smoke._fault_precondition(stderr) == {
        "mode": 0,
        "dac_override": False,
        "dac_read_search": False,
    }
    assert smoke._fault_precondition("noise") == {}


def rule(action: str, effect: str, resource: str = "*") -> dict[str, str]:
    return {"action": action, "effect": effect, "resource": resource}


@pytest.mark.parametrize(
    "rules,permission,expected",
    [
        ([rule("*", "deny"), rule("read", "allow")], "read", "allow"),
        (
            [rule("external_directory", "allow"), rule("external_directory", "deny")],
            "external_directory",
            "deny",
        ),
        (
            [rule("external_directory", "deny"), rule("external_directory", "allow", "/narrow/*")],
            "external_directory",
            "deny",
        ),
        ([rule("external_directory", "deny"), rule("*", "allow")], "external_directory", "allow"),
        ([rule("read", "allow")], "grep", None),
        ([None, "not a rule", rule("grep", "allow")], "grep", "allow"),
    ],
)
def test_last_native_wildcard_rule_wins(rules: list, permission: str, expected: str | None) -> None:
    assert smoke.effective_wildcard_effect(rules, permission) == expected


def test_permission_probe_refuses_session_that_only_accepted_but_dropped_rules() -> None:
    client = mock.MagicMock()
    env = {"OPENCODE_PASSWORD": "private"}
    client._start_server.return_value = (mock.Mock(), "http://127.0.0.1:1/", ())
    client._create_session.return_value = "ses_test"
    client._request_json.side_effect = [
        {"data": [{"id": "build"}]},  # v2.2.7: a partial catalog while plugins load
        {"data": [{"id": "build"}, {"id": "ai-reviewer"}]},
        mock.DEFAULT,
        mock.DEFAULT,
    ]
    client._response_data.side_effect = [
        {
            "permissions": [
                rule("*", "deny"),
                rule("read", "allow"),
                rule("glob", "allow"),
                rule("grep", "allow"),
                rule("external_directory", "deny"),
            ]
        },
        {"permissions": []},
    ]
    with (
        mock.patch.object(smoke, "shipped_client", return_value=client),
        pytest.raises(AssertionError, match="retain the explicit external_directory deny"),
    ):
        smoke._prove_effective_permissions(env, Path("/root"))
    client._stop_server.assert_called_once()
    requests = client._request_json.call_args_list
    assert [request.args[1:] for request in requests[:3]] == [
        ("GET", "api/agent"),
        ("GET", "api/agent"),
        ("GET", "api/agent/ai-reviewer"),
    ]


def test_lost_pinned_binary_is_not_a_decoy_success(tmp_path: Path) -> None:
    client = mock.Mock()
    client._resolve_opencode_executable.return_value = "/ambient/opencode"
    with (
        mock.patch.object(smoke, "SMOKE_DIR", tmp_path),
        mock.patch.object(smoke, "shipped_client", return_value=client),
        mock.patch.dict(smoke.os.environ, {"PATH": "/usr/bin"}),
        pytest.raises(AssertionError, match="expected the pinned"),
    ):
        smoke._prove_pinned_opencode()
