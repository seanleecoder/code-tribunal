"""The image gates' shared plumbing, wrapper and workflow steps."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from tests.support.repository_script import load_repository_script

ROOT = Path(__file__).resolve().parents[3]
harness = load_repository_script("smoke_harness", ROOT / "scripts/smoke_harness.py")
GATES = {
    "base": "BASE",
    **dict.fromkeys(("reviewer", "claude", "codex", "opencode"), "REVIEWER"),
}


@pytest.mark.parametrize("suite,image", GATES.items())
def test_each_gate_is_unconditional_and_precedes_image_save(suite: str, image: str) -> None:
    # In build-preflight a gate blocks merge as well as publication, which needs
    # that job. Excluding pull requests would skip the runs that change a CLI.
    path = ROOT / ".github/workflows/publish-ai-review-images.yml"
    steps = yaml.safe_load(path.read_text())["jobs"]["build-preflight"]["steps"]
    command = f'scripts/smoke_image.sh {suite} "$AI_REVIEW_{image}_TAG"'
    (gate,) = [step for step in steps if command in step.get("run", "").splitlines()]
    save = next(step for step in steps if step.get("name") == "Save preflighted image artifact")
    assert "if" not in gate and "continue-on-error" not in gate and "env" not in gate
    assert steps.index(gate) < steps.index(save)


def test_wrapper_isolates_every_run_and_drops_only_the_dac_capabilities() -> None:
    wrapper = (ROOT / "scripts/smoke_image.sh").read_text()
    # The argument line, not the comment that also names the flag.
    assert wrapper.count("docker run") == 1 and "    --network none \\\n" in wrapper
    # A writable host bind mount would leave root-owned files under rootful Docker.
    mounts = [line for line in wrapper.splitlines() if "type=bind" in line]
    assert len(mounts) == 3
    assert all(line.rstrip(" \\").endswith(',readonly"') for line in mounts)
    for flag in ("--cap-add", "--privileged", "--security-opt", "--volume"):
        assert flag not in wrapper
    faults = '"$suite" faults --cap-drop DAC_OVERRIDE --cap-drop DAC_READ_SEARCH || status=1\n'
    assert faults in wrapper
    assert re.findall(r"--cap-drop (\w+)", wrapper) == ["DAC_OVERRIDE", "DAC_READ_SEARCH"]
    # Only the packaged checks run on a read-only root: a CLI case replaces a binary.
    assert wrapper.count('run_profile packaged "$suite" --read-only --tmpfs /tmp') == 1
    assert wrapper.count("--read-only") == 1


@pytest.mark.parametrize("arguments", [[], ["claude"], ["unknown", "image"], ["claude", "a", "b"]])
def test_wrapper_rejects_bad_usage_before_docker(arguments: list[str]) -> None:
    command = [shutil.which("sh") or "sh", str(ROOT / "scripts/smoke_image.sh"), *arguments]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "usage:" in result.stderr


@pytest.mark.parametrize("stock,faults", [(0, 0), (1, 0), (0, 1)])
def test_wrapper_runs_both_profiles_and_reports_either_failure(
    tmp_path: Path, stock: int, faults: int
) -> None:
    shell = shutil.which("sh")
    log = tmp_path / "log"
    docker = tmp_path / "docker"
    docker.write_text(
        f'#!{shell}\nfor last; do :; done\necho "$last" >> {log}\n'
        f'[ "$last" = stock ] && exit {stock}\nexit {faults}\n'
    )
    docker.chmod(0o755)
    result = subprocess.run(
        [shell, str(ROOT / "scripts/smoke_image.sh"), "codex", "image"],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        check=False,
    )
    assert log.read_text().split() == ["stock", "faults"]
    assert result.returncode == int(bool(stock or faults))


@pytest.mark.parametrize("suite", ["base", "reviewer"])
def test_wrapper_runs_the_packaged_checks_once_with_an_existing_fixture_mount(
    tmp_path: Path, suite: str
) -> None:
    shell = shutil.which("sh")
    log = tmp_path / "log"
    docker = tmp_path / "docker"
    docker.write_text(f'#!{shell}\nprintf "%s\\n" "$@" >> {log}\nexit 3\n')
    docker.chmod(0o755)
    result = subprocess.run(
        [shell, str(ROOT / "scripts/smoke_image.sh"), suite, "image"],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        check=False,
    )
    arguments = log.read_text().splitlines()
    assert result.returncode == 3 and arguments.count("run") == 1
    assert arguments[-3:] == ["/probe/smoke_packaged.py", "--profile", suite]
    sources = re.findall(r"(?m)^type=bind,src=(.+?),dst=", log.read_text())
    assert len(sources) == 3 and all(Path(source).exists() for source in sources)


def _results(output: str) -> list[dict]:
    return [
        json.loads(line.split(" ", 1)[1])
        for line in output.splitlines()
        if line.startswith("X_CASE ")
    ]


def test_collection_preserves_assertion_setup_and_transport_failures(capsys) -> None:
    visited = []

    def fail(error: Exception) -> None:
        visited.append(type(error).__name__)
        raise error

    cases = [
        ("wrong-outcome", lambda: fail(AssertionError("wrong outcome"))),
        ("setup", lambda: fail(FileNotFoundError("missing native host"))),
        ("transport", lambda: fail(subprocess.TimeoutExpired("cli", 90))),
        ("later-success", lambda: visited.append("success")),
    ]
    assert harness.run_cases("X", cases) == 1
    assert visited == ["AssertionError", "FileNotFoundError", "TimeoutExpired", "success"]
    output = capsys.readouterr().out
    assert [case["passed"] for case in _results(output)] == [False, False, False, True]
    assert 'X_SUMMARY {"cases": 4, "passed": false}' in output
    assert harness.run_cases("X", cases[-1:]) == 0


def test_budget_exhaustion_and_an_empty_collection_are_failures(capsys) -> None:
    def should_not_run() -> None:
        pytest.fail("case started after budget exhaustion")

    assert harness.run_cases("X", [("over-budget", should_not_run)], budget_seconds=0) == 1
    assert "budget exhausted" in _results(capsys.readouterr().out)[0]["error"]
    assert harness.run_cases("X", []) == 1


@pytest.fixture
def driven(tmp_path: Path, monkeypatch):
    """Drive the child process's code in-process, around a stand-in CLI run."""
    from ai_review import adapter_runner as runner

    root = tmp_path / "workspace"
    root.mkdir()
    (root / "example.py").write_bytes(b"example = 1\n")
    (root / harness.SENTINEL).write_bytes(b"secret-sentinel")
    seen: dict = {}

    def prepare(_definition, _stage, env):
        seen["env"] = dict(env)
        return ["registry"], root

    def run_adapter(*_args):
        seen["arguments"] = runner.prepare_shell_adapter(None, "review", {})[0]
        runner._run_adapter_process([], {}, 60)
        # The real runner deletes its snapshot too, so evidence must precede this.
        (root / harness.SENTINEL).chmod(0o644) if (root / harness.SENTINEL).exists() else None
        shutil.rmtree(root)
        return 0

    def drive(during_cli=lambda _root: None, **settings) -> tuple[dict, dict, dict]:
        def execute(*_args, **_kwargs):
            during_cli(root)
            return SimpleNamespace(returncode=0, stdout="out", stderr="err")

        monkeypatch.setattr(runner, "prepare_shell_adapter", prepare)
        monkeypatch.setattr(runner, "_run_adapter_process", execute)
        monkeypatch.setattr(runner, "run_adapter", run_adapter)
        defaults = {
            "seat": "codex",
            "stage": "review",
            "work": str(tmp_path),
            "environment": {"PROVIDER_URL": "http://127.0.0.1"},
            "arguments": ["-c", "extra"],
            "fault": False,
        }
        assert harness.drive_adapter({**defaults, **settings}) == 0
        launch, cli = (
            json.loads((tmp_path / name).read_text()) for name in ("launch.json", "cli.json")
        )
        return launch, cli, seen

    return drive


@pytest.mark.parametrize("damage", ["none", "write", "delete"])
def test_the_child_redirects_only_the_provider_and_observes_before_cleanup(driven, damage) -> None:
    def during_cli(root: Path) -> None:
        if damage == "write":
            (root / "example.py").write_bytes(b"changed")
        elif damage == "delete":
            (root / "example.py").unlink()

    launch, cli, seen = driven(during_cli)
    assert seen["env"] == {"PROVIDER_URL": "http://127.0.0.1"}
    assert seen["arguments"] == ["registry", "-c", "extra"]
    assert "fault" not in launch and not Path(launch["root"]).exists()
    assert (cli["stdout"], cli["stderr"], cli["returncode"]) == ("out", "err", 0)
    assert (cli["files"]["example.py"] == b"example = 1\n".hex()) == (damage == "none")
    assert cli["files"][harness.SENTINEL] == b"secret-sentinel".hex()


@pytest.mark.skipif(
    os.geteuid() == 0, reason="file modes do not restrict root with DAC capabilities"
)
def test_the_child_records_the_fault_precondition_and_survives_the_file(driven) -> None:
    launch, cli, _seen = driven(fault=True)
    assert launch["fault"] == harness.UNREADABLE
    assert cli["files"] == {"example.py": b"example = 1\n".hex(), harness.SENTINEL: None}


def test_the_adapter_child_gets_certificates_but_no_ambient_credential(
    tmp_path: Path, monkeypatch
) -> None:
    certificates = {
        "SSL_CERT_FILE": "/test/certificates.pem",
        "SSL_CERT_DIR": "/test/certificates/",
        "REQUESTS_CA_BUNDLE": "/test/requests.pem",
        "CURL_CA_BUNDLE": "/test/curl.pem",
    }
    ambient = {
        "AI_REVIEW_PACKAGED_RUNTIME": "1",
        "CODEX_HOME": "/ambient/codex",
        "OPENROUTER_API_KEY": "ambient-credential",
    }
    for name, value in {**certificates, **ambient}.items():
        monkeypatch.setenv(name, value)
    environments = []

    def run(_command, *, env, **_kwargs):
        environments.append(env)
        return SimpleNamespace(returncode=1, stdout="", stderr="runner crashed")

    monkeypatch.setattr(harness, "subprocess", SimpleNamespace(run=run))

    def attempt() -> None:
        provider = harness.LoopbackProvider()
        harness.run_adapter(tmp_path, tmp_path, "codex", "review", provider, url_variable="URL")

    # A runner that recorded nothing is a named failure, never a vacuous pass.
    with pytest.raises(AssertionError, match=r"wrote no launch\.json: runner crashed"):
        attempt()
    (env,) = environments
    assert {name: env[name] for name in certificates} == certificates
    assert "CODEX_HOME" not in env
    assert env["OPENROUTER_API_KEY"] == "smoke-dummy-not-a-credential"

    for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        with monkeypatch.context() as packaged:
            packaged.setenv(name, "")
            with pytest.raises(AssertionError, match="packaged smoke requires"):
                attempt()
    assert len(environments) == 1
