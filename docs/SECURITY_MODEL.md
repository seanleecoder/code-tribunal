# Security model

## Assets and trust boundaries

Protected assets include provider credentials, GitHub/GitLab mutation tokens,
repository content, model prompts/output, persisted finding state, and trusted
configuration. Code Tribunal makes no merge decision, so there is no verdict for
an attacker to forge into a merge; whether a change may merge is decided by
repository policy, outside this boundary.

Merge-request/pull-request content and all model output are untrusted. Prepare,
consensus, post, the protected templates, and their container images are
trusted deterministic components. The outer CI job is trusted and can see
CI-provided variables; isolation claims apply to reviewer subprocesses, not to a
hostile replacement of the trusted job definition.

## Data flow

Every review sends source code to a third party. All three reviewers call
OpenRouter, which passes the request to the provider of the configured model.

| Stage | What is sent |
|---|---|
| Review | Project path, branch names, commit SHAs, the complete diff, the shipped rules, and the title, category, status and path of earlier findings. Reviewers can also open any file in the repository snapshot, changed or not; what they read is sent too. |
| Critique | The same context without the diff or the snapshot, plus the findings of all reviewers. Findings can quote code. |

The snapshot leaves out `.git`, `.ai-review-local` and the
[agent configuration files](#repository-snapshot-containment). On GitHub it also
leaves out:

- A top-level `inputs/` folder, because prepare writes its output to that path.
- Hidden files and folders, whose names start with a dot, because the artifact
  upload drops them.

Changes to files that the snapshot leaves out can still appear in the diff.

A secret committed to the repository can be read and sent. Code Tribunal redacts
secrets in review and critique adapter logs and diagnostics and in the visible text
of posted comments. This is best effort: it matches a fixed list of known formats.
Others stay readable, for example a GitHub fine-grained token (`github_pat_...`) or a
password inside a database URL. The following can contain unredacted text even for
known formats:

- Model requests.
- Review findings, critiques, pooled findings and consensus output, which are
  stored as CI artifacts.
- Publication warnings in `out/post/post_result.json`, which can include raw
  platform error text.
- File paths in the review state embedded in the summary comment. In 5.0.0 and earlier,
  the state also contains unredacted finding titles, symbols and diff hunk headers.

The prompt does not contain the change's title, description or discussion, or any
platform token.

Your GitHub or GitLab instance also stores:

- **CI artifacts:** the diff, the snapshot, adapter diagnostics (`out/status/`),
  review findings (`out/findings/`), critiques (`out/critiques/`), a copy of the pooled
  findings for each critic (`out/pooled_findings/`), the consensus output
  (`out/consensus/consensus.json`), and the post result (`out/post/post_result.json`).
  The GitLab template sets consensus and post artifacts to expire after 30 days and
  prepare, review and critique artifacts after seven days. GitLab settings can keep
  them longer. See [retention](reference/artifacts-and-schemas.md) for both platforms.
- **Posted comments:** findings and a summary with embedded review state. Anyone who can
  read the change can decode the state. See
  [what it stores](#state-authenticity-and-integrity).
- **Job logs:** the logs of every job in the review.

If a secret leaks, rotate it, then look for copies in the CI artifacts, the job logs
and the posted comments, including their edit history and the embedded review state.

Code Tribunal does not control:

- **What OpenRouter and model providers keep or train on.** Read OpenRouter's
  [privacy policy](https://openrouter.ai/privacy) and its page on
  [provider logging](https://openrouter.ai/docs/guides/privacy/provider-logging),
  which also explains the account settings that restrict providers.
- **What the reviewer CLIs report to their vendors.** Releases after 5.0.0 turn
  off Claude Code's [usage metrics](https://code.claude.com/docs/en/data-usage); 5.0.0
  and earlier do not. Code Tribunal does not turn off other reporting by the reviewer
  CLIs.
- **Other network connections.** See [network egress](#network-egress--open-risk).

## Current mitigations and residual risks

### Trusted CI delivery and reviewer credentials

Mitigations include protected immutable GitLab includes, a protected external
CI configuration or pipeline policy for the consumer composition, consumer trust
auditing, GitHub `pull_request` execution,
digest-pinned images, reviewer-specific credential selection, scrubbed
subprocess environments, read-only/no-shell reviewer policies, model/endpoint
validation, and secret redaction.

GitHub consumers pin the reusable workflow to a reviewed release commit. Its
`github` and `vars` contexts belong to the caller, and checkout still fetches the
caller's PR revision. The caller grants token permissions and forwards provider
and resolution secrets. Platform tokens stay in prepare/post. `OPENROUTER_API_KEY`
reaches every reviewer job; the runner's credential allowlist isolates each
reviewer subprocess. See [credential visibility](configuration.md#credentials).
Caller workflow `env` is not inherited.
The called workflow retains the same-repository PR guard and rejects unsupported
events, including `pull_request_target`, before prepare. See the
[GitHub installation guide](getting-started/github.md) for caller configuration.

Executable coverage includes
[`test_adapter_runner.py`](../ai-review/tests/unit/test_adapter_runner.py),
[`test_openrouter_adapters.py`](../ai-review/tests/unit/test_openrouter_adapters.py),
and the canonical-template contract tests.

Residual risk: deployment protection settings are external state and must be
proved per deployment. The Candidate Canary's `hostile` campaign targets a merge
request from an **unprotected** ref with a direct include. The 3.0 release's
retained [cutover acceptance](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/docs/evidence/CONSUMER-PROJECTS.md#exact-pair-30-cutover-acceptance)
records the direct-include canary. Run `hostile` again when the trust boundary
changes, as the [release checklist](development/release-process.md#release-pull-request-checklist)
requires. Its assertions are listed under
[Candidate Canary](../CONTRIBUTING.md#candidate-canary), and the body of each
release that ran it records the run.

It does not scan every job trace and artifact for exact credential values. So
“credential isolated” means that scope plus the tested subprocess
allowlist and template design — not a completed claim about every installation.
Fork-based merge requests and protected-ref insiders are untested.

That same probe established a limit worth stating plainly here: **the trusted
image pin is not enforced inside the pipeline.** A consumer `.gitlab-ci.yml` that
declares the image variables in its own top-level `variables:` can run the stages
on an arbitrary image, and no stage verifies what it is running. Containment
comes from credential withholding. `scripts/pipeline_trust.py` rejects reserved
job replacements but runs out-of-band; it does not audit arbitrary variable
values or every unrelated include. Do not read “digest-pinned templates” as a
runtime guarantee against a hostile consumer config.

No in-pipeline check can close this. The consumer CI file composes the pipeline,
so the edit that swaps the image can also delete a verification job, a required
audit stage, or the variable a check compares against, and a substituted image
will not run a check that lives in the trusted image. The boundary is outside
the consumer CI file: the composition must come from a project merge-request
authors cannot edit, and no author-written job may run in a pipeline that receives protected
credentials. A protected external CI configuration file or an
`override_project_ci` pipeline execution policy meets that bar. An
`inject_policy` policy does not, because project jobs still run beside the
injected ones.

Pipeline variables are a second route to the image pins. The template runs on
`web` and `api` pipelines whose caller supplies `CI_MERGE_REQUEST_IID`, and a
pipeline variable overrides the template's image variables. A user allowed to
run pipelines on a protected branch can therefore substitute the image without
editing any CI file, so restricting pipeline variables is part of the boundary.
The same route reaches fork content: such a pipeline may name a fork merge
request, and it carries no `CI_MERGE_REQUEST_SOURCE_PROJECT_ID`, so prepare's
fork guard does not fire and every seat reviews the fork's diff with protected
credentials. Restrict pipeline variables even after protecting the CI file.

[Protect the CI composition](getting-started/gitlab.md#protect-the-ci-composition)
gives the settings and schedules `pipeline_trust.py` so that composition drift is
detected without an operator remembering to run it.

### Repository snapshot containment

GitHub automatic runs check out the event's head SHA; manual runs check out the
selected PR's head ref and pass its checked-out SHA to prepare. Checkout fetches
files without running repository code and does not persist credentials. Prepare
runs with `python -P` and the trusted image's `PYTHONPATH`, so Python cannot import
a checkout's top-level `ai_review` package before validation. It keeps the
checkout as its working directory to validate the PR number, same-repository
origin, API revision and clean checkout before collecting the diff or snapshot.
It fetches the diff by immutable base/head SHAs and rechecks the API revision and
checkout before publishing the manifest. The staged bundle is published only
after those checks pass.

GitHub and GitLab prepare reject output-directory symlinks and checkout-owned
symlinked parents before removing or writing any bundle entries. Host aliases for
the workspace or external scratch directories are allowed; links owned by the
checkout are rejected even when reached through those aliases. Repository content
cannot redirect those writes through a tracked `inputs` link. The local fixture
command still permits an explicitly selected output-directory symlink to scratch.

GitLab prepare likewise binds the selected API source revision to a clean Git
checkout before collecting the diff and rechecks both before publishing inputs.
It creates an isolated checkout from locally available objects under a fresh Git
configuration; runner files, hooks, filters, credentials and synthetic merge-tree
contents are not copied into it. Git children receive a restricted environment
without platform/provider tokens and cannot fetch missing objects. Temporary
object-store references stay local to prepare and are removed with the checkout.
Snapshots contain committed LFS pointers and superproject files, not hydrated
objects or expanded submodules. Missing objects fail closed; the
[installation contract](getting-started/gitlab.md#source-revision-and-snapshot)
describes pipeline-mode and shallow-history availability limits.

All trusted GitLab Python entry points, including the reviewer wrapper that
launches the credential-scrubbing adapter runner, use `-P` with the trusted
image's `PYTHONPATH`. The wrapper is shipped in the image, so this guarantee needs
the matching rebuilt image/template pair; changing only a template cannot update
an older image's wrapper.

Prepare rejects symlinks and FIFO/socket/device nodes. On Linux and macOS it
uses descriptor-relative `O_NOFOLLOW`/`O_DIRECTORY` traversal and fails closed
where those primitives are unavailable. Directory depth is capped. A hostile
checkout cannot copy a symlink target such as `/proc/self/environ` into the
uploaded bundle.

Prepare also leaves out, at every depth, the files a reviewer CLI would read from
its working tree as instructions or project configuration, such as `AGENTS.md`,
`CLAUDE.md`, `.gitignore`, and each CLI's own config files and directories. Omitting
Git ignore rules keeps OpenCode's isolated Git root from hiding snapshot files
from directory-wide searches. The list is
`_REVIEWER_AGENT_FILE_NAMES` in
[`input_bundle.py`](../ai-review/src/ai_review/input_bundle.py). A merge request
cannot steer a reviewer through them. The diff still shows changes to these
files, but no reviewer can read their full contents. Because they are never
opened, a symlinked `CLAUDE.md` is left out instead of rejecting the snapshot.

The hostile-symlink and no-follow behavior is exercised in
[`test_input_bundle.py`](../ai-review/tests/unit/test_input_bundle.py).

Codex runs with its shell tool disabled, because its shell sandbox cannot start
under default Linux container policies. Its review reads the copied snapshot only
through the trusted
[`codex_repo_tools`](../ai-review/src/ai_review/codex_repo_tools.py) MCP server,
which Codex starts outside any sandbox. That server therefore enforces the
boundary itself: it resolves every requested path, symlinks included, inside the
snapshot, rejects absolute paths, and bounds file, listing and search output.
It runs the image's pinned `rg` with fixed arguments, a file-size limit and a
timeout. The server has no write operation. It runs in isolated Python mode
and allowlists process variables and the certificate paths that the runner
and Codex pass through. A
provider credential or other unexpected variable stops the server at startup
and makes the review fail. Codex's remaining `apply_patch` tool is
rejected by its read-only policy and writes only to the disposable copy. The
[image gate](development/testing.md#codex-image-gate) checks containment,
credential refusal, the pinned tool set and unchanged bytes. The registry also
disables Codex's provider-hosted web search.

Residual risk: the image gate pins the tool set only for the configured default
and `openai/gpt-6.1-sol`; other models can offer other tools, still without a
shell. Codex's event stream, tool results included, counts toward the runner's
32 MiB adapter output limit; a run that exceeds it fails visibly rather than
being admitted. Repository names and file text reach the model as they are, so crafted
content can look like other entries; model output is untrusted either way.
Intentionally tracked symlinks are unsupported. Hard links to
outside same-filesystem content are not explicitly checked, although ordinary
Git checkouts cannot create them.

### State authenticity and integrity

State v2 is accepted only from the expected bot author and carries a mandatory
payload checksum inside the summary comment. Inaccessible, corrupt, duplicate,
or unmigrated state stops prepare/post. No current release decodes v1 state;
the offline converter ships only in `v3.1.1`, has no platform access, and is
described in [convert a v1 ledger](operations.md#convert-a-v1-ledger).

The state is encoded, not encrypted: anyone who can read the change can decode it.
It stores finding titles, file paths, line numbers and hashes. It does not store hunk
headers or symbols, which copy source text. Titles are redacted like the visible
comment, which catches only known secret formats. File paths are stored exactly,
because matching compares them.

Post reads and updates only a summary comment the bot authored; another
participant's note carrying the summary marker is ignored with a warning.
Human commands require platform authorization. Cross-stage run/config bindings
prevent accidental evidence mixing: review, critique, consensus, and post each
admit the manifest's complete resolved configuration and verify that it
reproduces the manifest's `effective_config_sha256` before consequential work.
They resolve no configuration of their own. Post refuses a
consensus artifact whose `run_id`, `head_sha`, or `input_manifest_sha256` does
not match the manifest. These bindings detect misconfiguration and mixed runs;
they are not tamper protection, because whoever writes an artifact also chooses
the values it records.

Consensus uses current-run evidence only. Posting matches groups to the latest
authenticated state; ambiguous or already-claimed matches use summary fallback
and protect candidate threads from automatic resolution. Authorized commands
naming a candidate still apply.

Review and critique outcomes are untrusted input to pooling and consensus. The
trusted runner writes them in jobs that also run model CLIs with tool access.
One admission path validates the stage schema and count arithmetic, binds the
filename to a trusted registry identity, and checks exact manifest run/config
bindings on every delivered outcome, including failures and skipped seats.
Duplicate identities, malformed files and non-skipped results for disabled seats
fail integrity validation. Missing files degrade execution health; they never
become successful empty evidence. These checks detect mixed or invalid transport,
not malicious rewriting by an actor who can also supply valid bindings.

Models do not author execution metadata or quality accounting. Eligibility and
accepted/omitted counts are derived from the admitted payload. Diagnostic fields
feed only observational `run_health`, never support, decisions or resolution
quorum. Health redacts the text again before truncation: a rewritten outcome
need not honor its `error_message_redacted` field name. Text over 8192 characters
is omitted rather than cut, since a cut can split a secret past recognition.
An outcome that cannot be encoded as UTF-8 fails admission. The consensus job log
prints each value after renderer-owned text on one line and breaks up GitHub's
legacy `##[` command prefix, so diagnostic text cannot run a workflow command.
Redacted parse/timeout files under `out/status/` and on-disk critique pools are
operator diagnostics and are never read back as evidence.

Author and hostile-state behavior is covered by
[`test_state_note_authenticity.py`](../ai-review/tests/security/test_state_note_authenticity.py)
and platform contract tests.

Residual risk: the checksum is not a signature. Compromise of the bot/platform
credential or trusted post job can create apparently authentic state. Token
rotation changes GitLab bot identity and causes old state to be distrusted.

### Network egress — open risk

Adapter validation pins supported provider endpoints, but the container or
runner does not enforce a network allowlist. A compromised or misbehaving
reviewer CLI may reach other destinations. Operators needing a hard egress
boundary must enforce it at the runner/network layer. This risk is open. Do not
describe endpoint validation as container network isolation.

### Forks and untrusted workflow changes

Canonical GitHub workflows skip external forks. GitLab protected variables are
withheld from unprotected refs; beyond that, a GitLab install is safe only with
the controls in
[Trusted CI delivery](#trusted-ci-delivery-and-reviewer-credentials).

## Failure policy

Failure behavior is not globally open or closed. See the executable
[failure matrix](operations.md#failure-behavior). Findings are not a failure
class: severity is an impact label and no finding causes a nonzero exit. Post and
state loss do fail the `post` job.

## Evidence

Executable security coverage lives under `ai-review/tests/security/` and in
snapshot, trust-template, adapter-environment, state-authenticity, artifact
integrity, and posting unit/integration tests. Each release body records the
Candidate Canary run that proved it live, and unexercised paths are the
[carried coverage gaps](evidence/RUNBOOK.md#carried-coverage-gaps).

## Reporting

Use the private process in [SECURITY.md](../SECURITY.md). Do not open a public
issue containing exploit details, credentials, proprietary source, or model
content.
