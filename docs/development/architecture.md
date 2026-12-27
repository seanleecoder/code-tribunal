# Architecture and trust boundaries

Models only propose findings. Deterministic code decides which ones become threads, and only
that code can write to the platform.

| Stage | Trust | Job |
|---|---|---|
| Prepare | trusted | Ties the diff, snapshot, configuration, saved state and revision together |
| Review, critique | untrusted model output | Writes findings and assessments that must match a schema |
| Consensus | trusted | Checks that the artifacts belong together, groups findings and decides |
| Post | trusted | Updates threads, summary and state. Its exit status says only whether publishing worked |

Reviewer processes get their provider credential, never a platform token. The
[security model](../SECURITY_MODEL.md) covers isolation, state and network risks.

GitHub has one
[reusable workflow](../../.github/workflows/ai-review-reusable.yml), which users call at a release
commit. This repository's own caller and the canary use the same workflow. GitLab has one
[template](../../ai-review/ci/review.gitlab-ci.yml).

## Compatibility boundary

Supported: versioned configuration and artifacts, the published behavior of containers and
templates, documented commands, and thread and state behavior.

Not supported: Python modules and helpers, logger names, exact log text, test fixtures,
undocumented variables, and orchestration files removed in a release migration. Change or delete
these freely; do not keep wrappers for them.

## Module ownership

Dependencies point from platform code to orchestration to pure planning and policy.
[`test_import_boundaries.py`](../../ai-review/tests/unit/test_import_boundaries.py) enforces it
for the modules marked *pure*: they cannot import a platform client or `requests`.

| Module | Owns |
|---|---|
| `input_bundle.py` | Prepare: revision, diff, snapshot and prior state |
| `config.py`, `reviewers.py` | Configuration and its digest; the reviewer registry |
| `adapter_runner.py` | Running one reviewer for one stage |
| `reviewer_setup.py` | CLI arguments, private state, workspaces and schemas for a reviewer |
| `adapter_process.py`, `adapter_output.py`, `adapter_artifacts.py` | Reviewer process and environment; parsing its output; redacted diagnostics |
| `opencode_client.py`, `codex_repo_tools.py` | The OpenCode reviewer; Codex's repository tools |
| `schema.py` | Schema validation, and building and checking outcomes |
| `outcomes.py` (*pure*) | Admitting outcome files that CI transported |
| `consensus.py` | Consensus entry point and reducer |
| `grouping.py`, `critique.py` (*pure*) | Grouping findings; applying critiques |
| `consensus_policy.py` | The only surface/FYI decision, `apply_group_decision` |
| `run_health.py` (*pure*) | Review health. It feeds no decision |
| `post.py`, `posting.py` | Post entry point; the only layer that changes the platform |
| `state_plan.py`, `summary_render.py`, `notes.py` (*pure*) | Planning state changes; the summary comment; parsing markers and notes |
| `memory.py` | Encoding, checking and compacting saved state |
| `commands.py` | `/ai-review` commands and who may use them. It calls the platform |
| `consensus_errors.py` (*pure*) | One exception. It imports nothing from the package, which prevents an import cycle |

JSON schemas define the artifacts; `types.py` only annotates them and need not list every field.
Do not add a checker that compares the two.

Breaking one of these rules causes no obvious error:

**Configuration and versions**

- Prepare resolves defaults, YAML and variables once. Later stages use the configuration in the
  manifest and never read YAML or their own environment for it.
- Producers and consumers come from one image pair. Nothing reads an older artifact or state
  version. The v1 state converter exists only in `v3.1.1`; see
  [convert a v1 ledger](../operations.md#convert-a-v1-ledger).

**Reviewers**

- The registry chooses each reviewer's launcher and output decoder. No decoder guesses the
  format, and `_coerce_adapter_root` is the only place that normalizes a decoded answer.
- Codex's decoder checks that the run was healthy before it reads the answer. The rules are in
  the docstring of `_load_codex_stream`, and the [image gate](testing.md#codex-image-gate) tests
  them.
- Codex has no shell
  ([decision](../decisions/0003-product-invariants-and-complexity-envelope.md#amendment-2026-11-17-no-shell-codex)).
  `codex_repo_tools.py` uses only the standard library and imports nothing from the runner.
- A review gets a copy of the snapshot, a critique an empty folder. Shell adapters only check
  prerequisites and start the CLI. The image build probes Claude with the runtime's own argument
  builder, so the two cannot differ.
- Models write only content and diff positions, or short critique references. `schema.py` checks
  positions against the prepared diff and adds all metadata. The runner keeps the critique pool
  in memory; the copy on disk is for diagnosis only.
- One batch file is the complete outcome of a job.

**Posting and state**

- Each group is matched once against the complete saved state. A match keeps its old ID; an
  unclear match goes to the summary. Neither changes the decision.
- The summary reserves room for the state and health before it shortens findings.
- The state schema checks every read and write. State is tied to its change: on GitLab by a
  strict project ID, on GitHub by the authenticated comment, because a repository can be renamed.
- `posting.post_inline` and `posting.finalize_state` change the shared result and planned records
  **in place**, and callers rely on that.
