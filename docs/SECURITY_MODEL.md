# Security model

## Assets and trust boundaries

Code Tribunal protects provider credentials, platform tokens, repository content, model
prompts and output, saved review state and trusted configuration. It makes no merge
decision, so there is none to forge.

| Trusted | Untrusted |
|---|---|
| Prepare, consensus, post, the protected templates and the container images | The content of the change, and all model output |

The CI job itself is trusted and sees the CI variables it is given. Isolation claims cover
the reviewer processes inside it, not a job definition that an attacker replaced.

## Data flow

Every review sends source code to a third party. All three reviewers call OpenRouter,
which passes the request to the provider of the configured model.

| Stage | What is sent |
|---|---|
| Review | Project path, branch names, commit SHAs, the complete diff, the shipped rules, and the title, category, status and path of earlier findings. Also any file a reviewer opens in the repository snapshot, changed or not. |
| Critique | The same without the diff and snapshot, plus the findings of all reviewers, which can quote code. |

The change's title, description and discussion, and platform tokens, are not sent.

The snapshot leaves out `.git`, `.ai-review-local` and
[agent configuration files](#repository-snapshot-containment). On GitHub it also leaves out
a top-level `inputs/` folder, which prepare uses itself, and hidden files and folders, which
the artifact upload drops. The diff can still show changes to all of these.

**A secret committed to the repository can be read and sent.** Code Tribunal redacts secrets
in adapter logs and diagnostics and in the visible text of comments. This is best effort and
matches a fixed list of formats. It misses, for example, a GitHub fine-grained token
(`github_pat_...`) or a password inside a database URL. Even known formats can stay
unredacted in:

- model requests;
- findings, critiques, pooled findings and consensus output, stored as CI artifacts;
- warnings in `out/post/post_result.json`, which can include raw platform errors;
- file paths in the saved state. In 5.0.0 and earlier, the state also contains unredacted
  finding titles, symbols and diff hunk headers.

Your GitHub or GitLab instance also stores:

- **CI artifacts:** the diff, the snapshot, adapter diagnostics, and the output of every
  stage; see [paths and retention](reference/artifacts-and-schemas.md). GitLab settings can
  keep them longer than the template asks.
- **Comments:** findings, and a summary with the saved state, which anyone who can read the
  change can [decode](#state-authenticity-and-integrity).
- **Job logs** of every job.

If a secret leaks, rotate it. Then look for copies in the artifacts, the job logs and the
comments, including their edit history and the saved state.

Code Tribunal does not control:

- **What OpenRouter and the model providers keep or train on.** Read OpenRouter's
  [privacy policy](https://openrouter.ai/privacy) and its page on
  [provider logging](https://openrouter.ai/docs/guides/privacy/provider-logging), which
  explains the account settings that restrict providers.
- **What the reviewer CLIs report to their vendors.** Releases after 5.0.0 turn off Claude
  Code's [usage metrics](https://code.claude.com/docs/en/data-usage); 5.0.0 and earlier do
  not. No other reporting is turned off.
- **Other network connections.** See [network egress](#network-egress--open-risk).

## Current mitigations and residual risks

### Trusted CI delivery and reviewer credentials

- Both platforms run digest-pinned images from a release commit: a protected include on
  GitLab, a reusable workflow on GitHub.
- The runner builds each reviewer's environment from scratch, with only that seat's
  credential. Platform tokens stay in prepare and post. On GitLab this is the only barrier
  between a reviewer and the other CI variables; see
  [credentials](configuration.md#credentials).
- Provider endpoints are fixed in the image, and model IDs are checked before use.
- The GitHub workflow rejects `pull_request_target` and other unsupported events before
  prepare. Workflow-level `env` in the caller does not reach it.

**Residual risk: the image pin is not enforced inside the pipeline.** Whoever edits the
consumer's `.gitlab-ci.yml` can run the stages on any image. No check inside the pipeline
can prevent this, because the same edit can remove the check. Only withholding credentials
contains it:

- The CI composition must come from a project that merge-request authors cannot edit, and no
  job they write may run in a pipeline that receives protected credentials. A protected
  external CI configuration file or an `override_project_ci` policy achieves this. An
  `inject_policy` policy does not, because project jobs still run beside the injected ones.
- Pipeline variables are a second way in, even with a protected CI file. The template runs
  on `web` and `api` pipelines that supply `CI_MERGE_REQUEST_IID`. A user allowed to run
  pipelines on a protected branch can override the image that way. They can also name a
  merge request from a fork: prepare's fork check does not fire, and every seat reviews the
  fork's diff with protected credentials. Restrict pipeline variables.

[Protect the CI composition](getting-started/gitlab.md#protect-the-ci-composition) gives the
settings. `scripts/pipeline_trust.py` detects a changed composition and replaced jobs, but
runs outside the pipeline and does not check every variable value or unrelated include.

**Residual risk: protection settings differ per deployment** and must be checked in each. The
Candidate Canary's `hostile` campaign tests a merge request from an unprotected branch with
a direct include. It runs when the trust boundary changes, as the
[release checklist](development/release-process.md#release-pull-request-checklist) requires;
the 3.0
[acceptance record](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/docs/evidence/CONSUMER-PROJECTS.md#exact-pair-30-cutover-acceptance)
covers the direct include. The canary does not search every job trace and artifact for exact
credential values. Merge requests from forks and insiders with access to protected branches
are untested. "Credential isolated" claims no more than this.

Tests: [`test_adapter_runner.py`](../ai-review/tests/unit/test_adapter_runner.py),
[`test_openrouter_adapters.py`](../ai-review/tests/unit/test_openrouter_adapters.py) and the
template contract tests.

### Repository snapshot containment

**Building the snapshot**

- Prepare runs no repository code. It starts Python with `-P`, so a package in the checkout
  cannot replace its own. On GitLab, all trusted Python entry points do the same; this needs
  an image and template from the same release.
- It ties the diff and snapshot to exact commits, and checks the revision and a clean
  checkout again before it publishes the bundle.
- On GitLab it uses a separate checkout built from local Git objects, without the runner's
  files, hooks, filters or credentials. It cannot fetch missing objects and then fails; see
  [source snapshots](getting-started/gitlab.md#source-revision-and-snapshot).
- It rejects symlinks and special files, limits folder depth, and refuses to write its output
  through a symlink that the checkout controls. Where the operating system cannot open files
  without following links, it stops.
- It leaves out, at every depth, the files that reviewer CLIs read as instructions or
  configuration, such as `AGENTS.md`, `CLAUDE.md` and `.gitignore`, even if they are symlinks.
  The full list is `_REVIEWER_AGENT_FILE_NAMES` in
  [`input_bundle.py`](../ai-review/src/ai_review/input_bundle.py). A change can therefore not
  steer a reviewer through them, though its diff still shows them.

**Reading the snapshot**

No reviewer has a shell or can write to the repository, and critics get no repository access.

- **Claude** gets only its `Read`, `Grep` and `Glob` tools, limited to the snapshot.
- **OpenCode** may only read, glob and grep inside its temporary folder. That folder has its
  own empty Git history and an isolated home, so neither the CI checkout nor project
  configuration is found. It uses the image's `rg`, and the seat fails if that is missing.
- **Codex** reads through a trusted server,
  [`codex_repo_tools`](../ai-review/src/ai_review/codex_repo_tools.py), which runs outside any
  sandbox and enforces the boundary itself. It resolves every path inside the snapshot,
  limits output, cannot write, and refuses to start if it finds a credential or other
  unexpected variable. Codex's own `apply_patch` tool is refused by its read-only policy,
  and web search is off.

The [image gates](development/testing.md#image-gates) check this with the real CLIs, and
[`test_input_bundle.py`](../ai-review/tests/unit/test_input_bundle.py) covers the snapshot.

**Residual risks**

- The Codex gate pins the tool set only for the default model and `openai/gpt-6.1-sol`. Other
  models can offer other tools, still without a shell.
- File names and contents reach the model as they are, so crafted content can look like
  something else.
- Hard links to files outside the checkout are not checked. An ordinary Git checkout cannot
  create them.

### State authenticity and integrity

- **Saved state** is accepted only from the expected bot author and with a valid checksum.
  State that is unreadable, damaged, duplicated or still
  [v1](operations.md#convert-a-v1-ledger) stops prepare and post. A comment by someone else
  that carries the marker is ignored with a warning.
- **It is encoded, not encrypted.** It holds finding titles, file paths, line numbers and
  hashes, but no hunk headers or symbols. Titles are redacted like the visible comment. Paths
  are stored exactly, because matching needs them.
- **Commands** count only from people whose access the platform confirms.
- **Artifacts** are checked at every stage for schema, reviewer identity, run and
  configuration; see [admission](reference/artifacts-and-schemas.md#outcomes-and-admission).
  This finds mixed or damaged files, not tampering: whoever can write an artifact can also
  write matching values.
- **Model output in comments** is shown as literal text, so it cannot inject Markdown or
  markers. Redaction happens first, and Code Tribunal's own marker stays outside the text.
- **Diagnostics** never affect a decision. The run health redacts error text again and omits
  text over 8192 characters, because cutting it could split a secret past recognition. Log
  output is kept from triggering GitHub workflow commands.

Residual risk: the checksum is not a signature. Whoever controls the bot's token or the post
job can write state that looks authentic. Rotating the token changes the bot identity on
GitLab, so older state is no longer trusted.

Tests: [`test_state_note_authenticity.py`](../ai-review/tests/security/test_state_note_authenticity.py),
[`test_prompt_injection_rendering.py`](../ai-review/tests/security/test_prompt_injection_rendering.py)
and the platform contract tests.

### Network egress — open risk

Nothing restricts the network of the container or runner. A compromised or misbehaving
reviewer CLI can reach other destinations. If you need a hard limit, enforce it in the runner
or network. Fixed provider endpoints are not network isolation.

### Forks and untrusted workflow changes

GitHub workflows skip external forks. GitLab withholds protected variables from unprotected
branches; beyond that, an installation is safe only with the controls under
[trusted CI delivery](#trusted-ci-delivery-and-reviewer-credentials).

## Evidence

Each release body names the Candidate Canary run that tested it live. Paths that no live run
has covered are listed under
[carried coverage gaps](evidence/RUNBOOK.md#carried-coverage-gaps). What fails a job is in the
[failure matrix](operations.md#failure-behavior).

## Reporting

Report vulnerabilities privately, as described in [SECURITY.md](../SECURITY.md).
