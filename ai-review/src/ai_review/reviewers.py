"""Trusted definitions for the supported first-party reviewer seats."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Literal

EndpointKind = Literal["anthropic_openrouter", "openrouter", "cursor_backend"]
ReviewerStage = Literal["review", "critique"]
OutputCodec = Literal["batch_json", "claude_stream_json", "codex_stream_json"]


class ReviewerRegistryError(ValueError):
    """The trusted reviewer registry is invalid or a reviewer is unsupported."""


@dataclass(frozen=True)
class ReviewerDefinition:
    reviewer_id: str
    # Exactly one launcher: a shell adapter beneath the trusted runtime root, or a
    # module of this package that the runner starts with its own interpreter. S07
    # moves every seat to the second form; OpenCode is the first (N07).
    adapter_path: str | None
    adapter_module: str | None
    credential_variables: frozenset[str]
    endpoint_kind: EndpointKind
    output_codec: OutputCodec
    supports_effort: bool
    supported_stages: frozenset[ReviewerStage]
    cli_arguments: tuple[str, ...]
    review_arguments: tuple[str, ...]
    critique_arguments: tuple[str, ...]
    effort_arguments: tuple[str, ...]
    state_directories: tuple[tuple[str, str], ...]
    environment: tuple[tuple[str, str], ...]
    home_files: tuple[tuple[str, str], ...]
    # COMPAT-015: a paused seat stays registered but cannot be selected.
    paused: bool


_ALL_STAGES: frozenset[ReviewerStage] = frozenset({"review", "critique"})
_OPENROUTER_CREDENTIALS = frozenset({"OPENROUTER_API_KEY"})


def _definition(
    reviewer_id: str,
    endpoint_kind: EndpointKind,
    *,
    output_codec: OutputCodec,
    adapter_module: str | None = None,
    supports_effort: bool = True,
    credential_variables: frozenset[str] = _OPENROUTER_CREDENTIALS,
    cli_arguments: tuple[str, ...] = (),
    review_arguments: tuple[str, ...] = (),
    critique_arguments: tuple[str, ...] = (),
    effort_arguments: tuple[str, ...] = (),
    state_directories: tuple[tuple[str, str], ...] | None = None,
    environment: tuple[tuple[str, str], ...] = (),
    home_files: tuple[tuple[str, str], ...] = (),
    paused: bool = False,
) -> ReviewerDefinition:
    return ReviewerDefinition(
        reviewer_id=reviewer_id,
        adapter_path=None if adapter_module else f"adapters/{reviewer_id}.sh",
        adapter_module=adapter_module,
        credential_variables=credential_variables,
        endpoint_kind=endpoint_kind,
        output_codec=output_codec,
        supports_effort=supports_effort,
        supported_stages=_ALL_STAGES,
        cli_arguments=cli_arguments,
        review_arguments=review_arguments,
        critique_arguments=critique_arguments,
        effort_arguments=effort_arguments,
        state_directories=state_directories or (("HOME", f"{reviewer_id}-home"),),
        environment=environment,
        home_files=home_files,
        paused=paused,
    )


# The MCP server name the Codex codec admits tool calls from.
CODEX_REPO_SERVER = "repo"
# The repository tools a Claude review is granted; its codec checks them.
CLAUDE_REPOSITORY_TOOLS = ("Read", "Grep", "Glob")
# Read asks for an absolute path, and Claude Code names its working directory only
# once, after our prompt. A guessed path outside it is refused.
_CLAUDE_ROOT_INSTRUCTION = (
    "The repository under review is in {root}. Give Read, Grep and Glob absolute paths "
    "inside that folder, such as {root}/src/example.py. If a call is refused, the path was "
    "outside that folder: correct it and call the tool again."
)
_CODEX_REPO_CONFIG = f"--config=mcp_servers.{CODEX_REPO_SERVER}"

# Stable (or deprecated, still default-on) feature flags of the pinned Codex
# CLI. The image gate pins the tool set that remains.
_CODEX_DISABLED_FEATURES = (
    "shell_tool",
    "view_image",
    "sleep_tool",
    "goals",
    "image_generation",
    "multi_agent",
    "apps",
    "plugins",
)

REVIEWERS: Mapping[str, ReviewerDefinition] = MappingProxyType(
    {
        "claude": _definition(
            "claude",
            "anthropic_openrouter",
            output_codec="claude_stream_json",
            cli_arguments=(
                "-p",
                "--safe-mode",
                "--model",
                "{model}",
                "--no-session-persistence",
                "--output-format",
                "stream-json",
                "--verbose",
                "--json-schema",
                "{schema_json}",
            ),
            review_arguments=(
                "--add-dir",
                "{root}",
                "--append-system-prompt",
                _CLAUDE_ROOT_INSTRUCTION,
                "--tools",
                ",".join(CLAUDE_REPOSITORY_TOOLS),
            ),
            critique_arguments=("--tools", ""),
            # --bare cannot authenticate through OpenRouter's Anthropic route.
            # The safe-mode flag and explicit stage tool lists are intentional.
            effort_arguments=("--effort", "{effort}"),
            environment=(
                ("ANTHROPIC_AUTH_TOKEN", "{OPENROUTER_API_KEY}"),
                ("ANTHROPIC_MODEL", "{model}"),
            ),
        ),
        "codex": _definition(
            "codex",
            "openrouter",
            output_codec="codex_stream_json",
            cli_arguments=(
                "exec",
                "--json",
                "--cd",
                "{root}",
                "--ephemeral",
                "--skip-git-repo-check",
                "--ignore-user-config",
                "--ignore-rules",
                "--sandbox",
                "read-only",
                # Reject writes at the sandbox boundary. In noninteractive exec,
                # asking for approval instead emits a failed file_change item.
                "--config",
                'approval_policy="never"',
                "--model",
                "{model}",
                "--config",
                'model_provider="openrouter"',
                "--config",
                'model_providers.openrouter.name="OpenRouter"',
                "--config",
                'model_providers.openrouter.base_url="{OPENROUTER_BASE_URL}"',
                "--config",
                'model_providers.openrouter.env_key="OPENROUTER_API_KEY"',
                "--output-schema",
                "{schema_path}",
                # No shell: Linux runners' default container policies block the
                # nested bwrap sandbox it needs. Drop tools a reviewer never uses.
                *(f"--config=features.{feature}=false" for feature in _CODEX_DISABLED_FEATURES),
                # Model metadata selects multi-agent V2; its documented config
                # hides the native sub-agent tools. Braces are format_map escapes.
                "--config=features.multi_agent_v2={{enabled=false, disable_native_tools=true}}",
                # A provider-hosted search is no repository tool. Code-mode models
                # do not offer it; this keeps it off whatever the model metadata.
                '--config=web_search="disabled"',
                "-",
            ),
            # Review reads the snapshot only through the trusted read-only MCP
            # server; critique has no repository tools. Paths are TOML strings.
            review_arguments=(
                _CODEX_REPO_CONFIG + ".command={python_toml}",
                _CODEX_REPO_CONFIG + '.args=["-I", {repo_tools_toml}, "--root", {root_toml}]',
                _CODEX_REPO_CONFIG + ".required=true",
                _CODEX_REPO_CONFIG + '.default_tools_approval_mode="approve"',
            ),
            effort_arguments=("--config", 'model_reasoning_effort="{effort}"'),
            state_directories=(("HOME", "codex-home"), ("CODEX_HOME", "codex-home")),
        ),
        "opencode": _definition(
            "opencode",
            "openrouter",
            output_codec="batch_json",
            adapter_module="ai_review.opencode_client",
            state_directories=(
                ("HOME", "opencode-home"),
                ("XDG_CONFIG_HOME", "opencode-config-home"),
                ("XDG_DATA_HOME", "opencode-data-home"),
                ("XDG_CACHE_HOME", "opencode-cache-home"),
                ("XDG_STATE_HOME", "opencode-state-home"),
                ("OPENCODE_CONFIG_DIR", "opencode-config-dir"),
                ("TMPDIR", "opencode-tmp"),
            ),
            environment=(
                # which("rg") must find the image's pinned binary before any
                # ambient executable or OpenCode's bundled copy.
                ("PATH", "/usr/local/bin:/usr/bin:/bin"),
                ("OPENCODE_DISABLE_CLAUDE_CODE", "1"),
                ("OPENCODE_DISABLE_CLAUDE_CODE_SKILLS", "1"),
                ("OPENCODE_DISABLE_MODELS_FETCH", "1"),
                ("OPENCODE_CONFIG_PROJECT_DISABLE", "1"),
                ("OPENCODE_DISABLE_FFF", "1"),
                ("OPENCODE_FILEWATCHER_DISABLE", "1"),
                ("OPENCODE_PRINT_LOGS", "1"),
                ("OPENCODE_LOG_LEVEL", "INFO"),
            ),
        ),
        # Pinned Cursor JSON mode aggregates intermediate answers. Text mode
        # emits the final answer for the shared strict batch codec.
        "cursor": _definition(
            "cursor",
            "cursor_backend",
            output_codec="batch_json",
            credential_variables=frozenset({"CURSOR_API_KEY"}),
            supports_effort=False,
            # The reviewer image does not ship the Cursor CLI.
            paused=True,
            cli_arguments=(
                "-p",
                "--output-format",
                "text",
                "--trust",
                "--sandbox",
                "disabled",
                "--mode",
                "ask",
                "--model",
                "{model}",
            ),
            home_files=(
                (
                    ".cursor/cli-config.json",
                    '{"permissions":{"allow":["Read(**)"],'
                    '"deny":["Write(**)","Write(/**)","Shell(*)"]}}',
                ),
            ),
        ),
    }
)

REVIEWER_IDS = frozenset(REVIEWERS)
PAUSED_REVIEWERS = frozenset(name for name, seat in REVIEWERS.items() if seat.paused)
# The seats a panel can use, in registry order.
ACTIVE_REVIEWERS = tuple(name for name in REVIEWERS if name not in PAUSED_REVIEWERS)


def trusted_runtime_root() -> Path:
    """Return the image-owned root derived from this installed package."""
    return Path(__file__).resolve().parents[2]


def get_reviewer_definition(reviewer_id: str) -> ReviewerDefinition:
    try:
        return REVIEWERS[reviewer_id]
    except KeyError:
        raise ReviewerRegistryError(f"unknown reviewer: {reviewer_id}") from None


def resolve_adapter_path(
    definition: ReviewerDefinition, *, runtime_root: Path | None = None
) -> Path:
    """Resolve a registry shell adapter beneath the installed trusted runtime root."""
    if definition.adapter_path is None:
        raise ReviewerRegistryError(f"reviewer {definition.reviewer_id} has no shell adapter")
    relative_path = Path(definition.adapter_path)
    if relative_path.is_absolute():
        raise ReviewerRegistryError(
            f"reviewer {definition.reviewer_id} adapter path must be relative"
        )

    root = (runtime_root or trusted_runtime_root()).resolve()
    resolved = (root / relative_path).resolve()
    if not resolved.is_relative_to(root):
        raise ReviewerRegistryError(
            f"reviewer {definition.reviewer_id} adapter path escapes trusted runtime root"
        )
    return resolved


def adapter_command(definition: ReviewerDefinition) -> list[str]:
    """The argv the runner spawns for one seat.

    A module seat runs under the runner's own interpreter, which is the trusted one
    by construction, with ``-P`` so the job's working directory cannot shadow the
    package; ``adapter_python_path`` pins the import root for every seat.
    """
    if definition.adapter_module is not None:
        return [sys.executable, "-P", "-m", definition.adapter_module]
    return [str(resolve_adapter_path(definition))]


def mock_adapter_command(reviewer_id: str, stage: str) -> list[str]:
    """The argv for the deterministic mock standing in for one seat.

    It runs under the same trusted interpreter and ``-P`` rule as a module seat and
    emits that seat's transport, so the runner parses it like the real seat.
    """
    return [
        sys.executable,
        "-P",
        "-c",
        "from ai_review.mock_reviewer import cli; raise SystemExit(cli(adapter_output=True))",
        reviewer_id,
        stage,
    ]


def adapter_python_path() -> str:
    """The import root every seat runs from: this installed package's own."""
    return str(trusted_runtime_root() / "src")
