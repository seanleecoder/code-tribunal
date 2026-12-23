# Testing strategy

Tests are organized by the boundary they protect:

- `unit/` pins parsing, configuration, adapters, consensus, posting, and
  workflow contracts.
- `contract/` keeps platform implementations and golden consensus cases aligned.
- `integration/` exercises prepare and publish behavior across fake platforms
  (`test_publish_e2e.py`), and the cross-revision thread lifecycle
  (`test_revision_lifecycle_e2e.py`).
- `security/` covers hostile model text and state authenticity.

Repository CI runs `make quality`. Live platform checks run in the Candidate
Canary before each release, because local fakes cannot prove protected-variable
behavior, platform token scope, required-check configuration, or real container
registry pulls. See the [release process](release-process.md).

When behavior changes, update the smallest relevant test and any schema-backed
golden file. Run `make update-golden` only for an intentional reducer contract
change and review the generated diff.

Test artifact producers and admission boundaries against the shipped JSON
schemas, with concrete artifacts; see [module ownership](architecture.md#module-ownership).

`make test` invokes pytest directly with coverage. `make docs-check` uses the
pinned native Lychee binary to check local Markdown links and anchors. The
historical `release/<version>.md` notes are frozen and not link-checked. GitLab
installation examples are validated by the pipeline-trust tests. Release tooling
is covered by `test_check_release.py`, which builds throwaway repositories and a
fixture signing key. IDs in the temporary-compatibility register are checked
against their code markers by `test_temporary_compatibility.py`.

## Codex image gate

`scripts/smoke_codex_batch_output.sh <reviewer-image>` runs the real pinned
Codex CLI, its shipped adapter and registry arguments inside the reviewer image
with `--network none` and default container security options. A scripted
loopback Responses provider drives code-mode tool calls; no credential or paid
provider is used. The loopback runner forwards the allowed certificate-path
variables and requires the two default CA bundle paths in the reviewer image.
Only the provider URL is redirected. The image workflow runs the gate
unconditionally, including on CLI pin bumps, and image handoff depends on it.

Codex runs without a shell (see the
[ADR-0003 amendment](../decisions/0003-product-invariants-and-complexity-envelope.md#amendment-2026-11-17-no-shell-codex)).
The gate collects every case under an overall bound and reports setup and
transport failures as failures:

- Both configured models read a random snapshot-only sentinel through
  `mcp__repo__read_file`; an empty review and a tool-free critique stay usable,
  and critiques are offered no repository tool.
- Listing and grep find the sentinel, and each call's own result is checked, so a
  failed listing or search cannot hide behind a later success; a no-match search
  returns a successful empty result. A tool-reported missing file and recovery
  after one stay usable, and so does a provider stream dropped before completion: Codex reports the reconnect as a top-level
  `error` event, retries once, and completes. That notice is the only top-level
  error the parser admits, so a reworded notice fails this case.
- Containment, for each of the two models: traversal and absolute paths are
  refused, and protected bytes outside the snapshot never reach the model. `exec_command`/`write_stdin` are
  absent at runtime. Both review and critique set `approval_policy="never"`
  with `--sandbox read-only`. The probe calls `apply_patch` and requires an
  explicit read-only sandbox rejection. A failed approval request does not
  qualify. The trusted parent independently checks that snapshot bytes are unchanged.
  The code-mode and direct tool sets are pinned, and `ALL_TOOLS` must list the
  repository tools, because Codex defers MCP tools in code mode.
- Verified filesystem faults run in a second container that drops only
  `DAC_OVERRIDE` and `DAC_READ_SEARCH`. The copied sentinel is mode 000, and each
  case first proves that precondition from the runner process. A failed read or
  search must reach the stream as a failed call (an item `error`, not a
  tool-reported result). A run whose attempts all failed this way is unusable
  even though the stub answers. A later successful call recovers the run. An
  invalid search pattern stays a tool-reported result.
- Negative controls: a terminal provider failure, a missing code-mode host
  (named from Codex's startup item), an unavailable tool server, and a
  credential in the tool server's environment all yield unusable outcomes. The
  last two must also show their own cause in Codex's stderr (a missing command,
  or a server that started and refused), so a rejected override cannot pass
  them. Malformed and truncated streams, a host that fails to open a session,
  and searches that all time out are covered by the codec's and tool server's
  unit tests.

## Claude image gate

`scripts/smoke_claude_batch_output.sh <reviewer-image>` runs the real pinned
Claude CLI through the image's own runner, registry argv and admission with
`--network none`. Only `ANTHROPIC_BASE_URL` is redirected, to a scripted
loopback Messages provider; no credential or paid provider is used. The stub
sends each repository call only after the previous call's result comes back.
The image workflow runs the gate unconditionally before image handoff.

- The stock container covers `Read`, `Grep` and `Glob`. Each must return the
  snapshot-only sentinel or file. A critique must be offered no repository tool.
- A second container drops only `DAC_OVERRIDE` and `DAC_READ_SEARCH`.
  - A matched `Read` control must still succeed.
  - The fault case reads the copied sentinel at mode 000. The CLI must report
    `EACCES: permission denied, open '<path>'` and still supply the scripted
    answer in a non-error terminal result. The runner must record
    `model_error` with its repository-tool health diagnostic. Each fault case
    first proves its precondition from the runner process.
  - These stay `success`:
    - a missing file, a no-match search, and `Grep` or `Glob` on a missing path;
    - an outside-root `Read` refusal;
    - an invalid `Grep` pattern and an invalid `Read` input;
    - a fault followed by a successful read.
- The wrapper's scratch is a container-local tmpfs, so a rootful daemon leaves
  nothing on the host.

The [captured streams](../../ai-review/tests/fixtures/claude/README.md) behind
the codec's benign allowlist came from the same harness.

Local Termux runs exercise the codec and driver logic, not Linux image
acceptance. The image gate proves the tool path with a scripted model that
already knows the tool names. A
[paid real-model check](https://github.com/seanleecoder/code-tribunal/actions/runs/44086897649)
before release established that the configured default model discovers the
deferred tools: it called `grep` and `read_file`, read an unchanged file the diff
called into, and completed without command execution.

The Candidate Canary panel adds a gateway caller whose behavior depends on the
unchanged demo access helper on GitHub and GitLab. The generated panel jobs pin
the candidate reviewer image and invoke the shipped launcher. The trusted runner
asks Claude, Codex and OpenCode to inspect the helper. After normal review
admission it records each seat's result from the transport that seat's codec
already admitted. That is Codex's execution stream, Claude's stream-json, or the
OpenCode session history, which the client reports as one boolean through a
runner-owned file outside the snapshot and the artifacts. A completed,
content-bearing `Read`/`read`/`read_file` or search result must contain content
from the helper. A requested path, a model's claim, an empty result or a no-match
search does not count. Each seat writes `canary/<reviewer>-repo-read.json`, and
each collector accepts only the matching review job's own file. The panel
validator checks every witness against the seat, run, effective configuration,
platform, fixture and reviewer image. The panel summary identifies each tested
model and reports `repository_read: true` for the three seats. The paused Cursor
seat is not in the panel. The lifecycle campaign accepts its artifact only as
`skipped`.
Build the candidate images from a source revision that includes the runner's
canary capture. Ordinary reviews may complete with no findings or tool calls.
The separate lifecycle campaign exercises live inline anchoring on a modified
existing file.

Configuration tables, headings, ordinary prose, and backticked code/test names
are reviewed by people rather than a documentation-policy checker. Review
changes to documented defaults, schema versions, and job names against their
[authorities](../decisions/0003-product-invariants-and-complexity-envelope.md#sources-of-truth).

## Grok Build candidate

For [ADR-0005](../decisions/0005-grok-build-reviewer.md), run
`scripts/probe_grok_startup.sh <reviewer-image>` on a Linux/amd64 Docker host.
The wrapper downloads the [candidate](../../ai-review/images/grok-cli.pin),
checks its SHA-256 and mounts it read-only into a separate disposable container
for each stage. The [first API-key comparison](https://github.com/seanleecoder/code-tribunal/actions/runs/49019780086)
found that the default route stopped before sending a request. Use a
[per-model binding](https://docs.grok.com/build/settings/reference) for the
synthetic key and let Grok unpack its private Node runtime in the disposable
container layer, outside the noexec temporary directory. The image retains
its existing reviewers.

Only loopback is available. The one-shot CLI cases run each stage with a
short control and a 500,000-byte ASCII prompt with `--verbatim`. Check the synthetic bearer key,
API path and model on every request. Measure the separate
[session title request](../decisions/0005-grok-build-reviewer.md#session-titles)
and return HTTP 401 to it. Require the complete prompt in every stage request,
with exactly `Read` and `Grep` for the native review controls and no tools
for critique. Reject short controls with HTTP 401 and require a nonzero exit.

The separate `review mcp` case uses the image's existing repository server
with a generated `[mcp_servers.repo]` entry in a fresh Grok home. The CLI
starts in an empty directory outside the generated snapshot. Require the
three direct server tools exclusively and a matching relative file read
with random content. An absent tool, a server startup refusal or ambiguous
tool results block qualification. Keep the existing server environment
checks intact. Continue to run the native controls even if this case fails.

[The first headless test](https://github.com/seanleecoder/code-tribunal/actions/runs/49064064478/job/150922145063)
showed that `--tools` accepts built-in names only. Passing the three
namespaced server tools left 15 unrelated tools available. The stub
rejected the request before issuing a tool call. Use the same overlapping
built-in allow and deny lists as critique, then check the actual request
for the server tools.

On a failed headless invocation, the probe runs `grok mcp list` and
`grok mcp doctor repo` after process cleanup. Report startup refusals
without logging the environment values. These commands diagnose server
configuration independently of the model request. The
[diagnostic launch](https://github.com/seanleecoder/code-tribunal/actions/runs/49064738265/job/150924287921)
failed the environment check. Do not infer successful attachment or
credential isolation from a server listing.

The two `acp` cases run [Grok's Agent Client Protocol interface](https://docs.grok.com/build/cli/headless-scripting.md)
in fresh containers. The image runner supervises a test client that starts
`grok agent stdio` in the same process group. Only the review
[`session/new` request](https://agentclientprotocol.com/protocol/v1/session-setup)
declares the fixed repository server. Neither stage configures a server in
TOML or grants client filesystem, terminal or delegated access. The client
sends the same 500,000-byte prompt as a text block and limits each reply
to 1 MiB and the exchange to 8 MiB of received data.

Require matching request and session IDs, a single `end_turn` completion,
the exact answer, clean exit and no surviving processes. Review must also
show the same relative read, call ID and random content at the provider
and in [ACP tool updates](https://agentclientprotocol.com/protocol/v1/tool-calls).
Reject any critique tool activity. The [first probe](https://github.com/seanleecoder/code-tribunal/actions/runs/49067298909/job/150932515938)
stopped on an unfamiliar notification. Ignore unrecognized one-way
notifications and keep waiting for the matching response. Deny delegated
requests and reject duplicate replies or turn activity outside the prompt.
The [corrected ACP run](https://github.com/seanleecoder/code-tribunal/actions/runs/49068781374/job/150937225532)
reached both stage requests. Neither contained the full prompt. Unlike
the one-shot `--verbatim --prompt-file` cases, ACP delivers the test input
as a `session/prompt` text block. Keep the same full-input requirement for
both transports. Do not count an advertised tool as a successful read.

For full prompts, require the scripted answer and a single terminal success.
Check the call ID, path and random fixture content in the CLI stream and the
correlated result at the stub. Compare an explicit read denial with requests
outside the allowed directory using only `dontAsk` and the snapshot allow
rules. Require permission errors and verify that the excluded file's random
marker never reaches the stub or CLI output. Check that the generated
workspaces remain unchanged. In each stage, stall a separate model request
until the image's process runner times out. Check for surviving processes
in the container's private PID namespace after every case.

To check whether Landlock alone can confine reads, run
`scripts/probe_grok_startup.sh <reviewer-image> landlock`. Its three cases
ask for a custom profile that extends `strict` without a `deny` list, in the
unmodified image without Bubblewrap. They report the kernel's Landlock
version and require Grok's own event showing that the profile was enforced.
`landlock` reads inside the snapshot.
`landlock-outside` reads under `/srv`, which the profile does not grant.
`landlock-tmp` reads a sibling of the snapshot in `/tmp`, which
[strict grants](https://docs.grok.com/build/features/sandbox). Both outside
reads must be refused by the kernel, not by a permission rule. On 2.0.15
[all three failed](https://github.com/seanleecoder/code-tribunal/actions/runs/51409882713/job/158850971856)
because the CLI refuses to start without Bubblewrap. Rerun them for a new
candidate pin.

To reproduce the [strict sandbox experiment](../decisions/0005-grok-build-reviewer.md#tool-isolation),
run `scripts/probe_grok_startup.sh <reviewer-image> strict` on a host with
`dpkg-deb`. This runs only the strict review case with a checksum-verified
Bubblewrap mount. It fails on the current GitHub runner. The regular PR
probe tests CLI permissions independently. Neither experiment establishes
production containment, live authentication, model availability or billing.
