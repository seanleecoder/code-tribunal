# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and this project follows semantic
versioning.

## [Unreleased]

## [4.0.0] - 2026-12-23

### Removed

- The reviewer image no longer contains the Cursor CLI, which is proprietary and
  has no confirmed redistribution licence. **Breaking:** the Cursor seat is paused,
  and prepare fails when a panel selects it. Before upgrading, remove `cursor` from
  `AI_REVIEW_REVIEWERS` and from any custom YAML that enables it; at least three
  seats must stay enabled.
- The reviewer image no longer contains the bubblewrap binary bundled with Codex.
  The Codex reviewer has no shell tool, so nothing used it.

### Added

- The reviewer image ships licence texts and third-party notices for Claude Code,
  Codex, ripgrep and OpenCode in `/opt/ai-review/licenses`. Both images ship Code
  Tribunal's own licence as `/opt/ai-review/LICENSE`.

### Changed

- Upgrade Claude Code to 2.1.357, Codex to 0.180.0 and OpenCode to 2.6.7.
- Refresh the Python 3.15.3-slim-trixie base digest.
- The reviewer image keeps Claude Code's npm packages exactly as installed. It
  previously removed the platform package that holds the same binary.
- The Candidate Canary and `make demo-preflight` use every seat that is not paused:
  Claude, Codex and OpenCode. They no longer need `CURSOR_API_KEY`. The
  `hostile` campaign still checks that a retained key is withheld.
- `make demo-preflight` requires every stored GitLab credential, including a retained
  `CURSOR_API_KEY`, to be protected and masked at every environment scope. It
  previously checked only the `*` scope.

### Upgrade

First remove `cursor` from `AI_REVIEW_REVIEWERS` and from any custom YAML that
enables it, and keep at least three seats. `CURSOR_API_KEY` is no longer used and
may be deleted; on GitLab, a retained key must stay protected and masked.

Then take the base image, reviewer image and canonical template together: GitHub
callers re-pin the reusable workflow to the release commit, and GitLab
deployments copy `ai-review/ci/review.gitlab-ci.yml` from `v4.0.0` unchanged.
Review state needs no migration from 3.x. A deployment that needs Cursor can stay
on 3.1.3.

### Known limitations

The [third-party notices](ai-review/images/licenses/THIRD_PARTY_NOTICES.md) are not
complete: several components embedded in Bun have no individual notice, and the
smaller Rust and JavaScript libraries inside the CLIs are not listed. Claude Code
is proprietary and ships unmodified under Anthropic's own terms.

GitLab source snapshots are live-tested only on detached merge request pipelines.
This release's canary is panel, lifecycle and hostile. The other
[carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks.

## [3.1.3] - 2026-12-22

### Changed

- Upgrade Claude Code to 2.1.354, Codex to 0.179.0 and OpenCode to 2.6.6.
- Codex 0.178.0 and later report code-mode execution as `tool_call` items. The
  Codex stream reader now accepts `exec` and `wait` calls and checks their
  lifecycle. They never count as repository reads: only the repository tool
  server's own results do. Unknown tools, reused item IDs and shell commands are
  still rejected.
- Refresh the Python 3.15.3-slim-trixie and Debian trixie-slim base digests, and
  upgrade the Node builder to 26.15.1, PyYAML to 6.0.5 and urllib3 to 2.8.1.
  Contributor mypy is 2.5.0, Ruff is 0.17.8 and types-PyYAML is
  6.0.12.20261220.

### Upgrade

Take the base image, reviewer image and canonical template together: GitHub
callers re-pin the reusable workflow to the release commit, and GitLab
deployments copy `ai-review/ci/review.gitlab-ci.yml` from `v3.1.3` unchanged.
No configuration or state change is needed from 3.1.2.

### Known limitations

Cursor's repository reads remain `unverified`, and its deny policy is still
unwitnessed at runtime. Cursor Agent stays at 2026.11.22-e9042b2, outside the
default roster and with `--sandbox disabled`; it was not probed again for this
release. GitLab source snapshots are live-tested only on detached merge request
pipelines. This release's canary is panel and lifecycle. The other
[carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks.

## [3.1.2] - 2026-12-12

### Changed

- Upgrade OpenCode to 2.5.1. OpenCode and Codex now share the ripgrep
  executable shipped with Codex, removing a separate download and version pin.
  The packaged OpenCode client stops before provider contact if the image’s
  ripgrep link is missing or unusable.
- Upgrade Codex to 0.177.3 and explicitly disable approval prompts for
  read-only reviews and critiques.
- Upgrade Cursor Agent to 2026.11.22-e9042b2.
- Upgrade Claude Code to 2.1.346. Refresh the Python base to
  3.15.3-slim-trixie, the Node builder to 26.15.0, pip to 26.3.1 and idna to
  3.22. Contributor Ruff is 0.17.7 and types-PyYAML is 6.0.12.20261206.
- State errors now tell a v1 ledger apart from a malformed or unsupported state
  marker. Only a v1 ledger points at the v1 conversion.

### Removed

- The offline v1 state converter `scripts/migrate_state_v2.py` and the 3.0
  upgrade and state migration procedures (COMPAT-009). A deployment still on
  2.x or earlier follows the 3.0 upgrade in the 3.1.1 documentation with the
  `v3.1.1` tools first. A change request with a v1 ledger on a 3.x deployment
  converts only that ledger with the `v3.1.1` converter.

### Fixed

- The Claude stream reader and the nonzero-exit diagnostic split stream-json
  records only at newlines. A literal U+0085, U+2028 or U+2029 in model or tool
  text no longer breaks a record and rejects a usable review with
  `SchemaValidationError`, matching the Codex codec.

### Upgrade

Take the base image, reviewer image and canonical template together: GitHub
callers re-pin the reusable workflow to the release commit, and GitLab
deployments copy `ai-review/ci/review.gitlab-ci.yml` from `v3.1.2` unchanged.
OpenCode now requires the ripgrep executable shipped with Codex. A deployment
still on 2.x follows the 3.0 upgrade in the 3.1.1 documentation before using
these images. A v1 ledger on a 3.x change request converts with the `v3.1.1`
converter; this release no longer ships that converter.

### Known limitations

Cursor's repository reads remain `unverified`. The Cursor runtime probe of this
reviewer image,
[run 48988883449](https://github.com/seanleecoder/code-tribunal/actions/runs/48988883449),
finished inconclusive: the filesystem stayed clean, the collector did not
witness the refusals, and `--sandbox enabled` could not start. Cursor stays
outside the default roster, and the shipped seat keeps `--sandbox disabled`.
Cursor Agent stays at 2026.11.22-e9042b2. The 2026.12.10 package names the
macOS-only SEA binaries from two bundles, so the image pruning guard rejects
it. GitLab source snapshots are live-tested only on detached merge request
pipelines. This release's canary is panel and lifecycle. The other
[carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks.

## [3.1.1] - 2026-11-27

### Fixed

- Codex reviews could not read repository files in v3.1.0. The image pruned
  Codex's native code-mode host, which models such as `openai/gpt-6.1-sol`
  require, and on Linux runners Codex's shell sandbox cannot start under default
  container security policies. Affected reviews saw only the inline diff and
  could report success with zero findings. The host is restored, and Codex now
  runs without a shell: review reads the snapshot through a trusted read-only
  repository tool server (`read_file`, `list_dir`, `grep`), and other optional
  Codex tools, including provider-hosted web search, are disabled. No runner
  security options are needed. Codex execution events reject missing-host,
  failed host session, terminal, unavailable-tool-server, unrecognized
  top-level error and wholly failed operational tool runs (including searches
  that all timed out) as `model_error`, excluding the seat from review success
  and resolution eligibility and exposing it in run health; a shell command
  event is rejected as a schema error. Empty reviews, tool-free critiques,
  no-match searches, tool-reported errors, recovery, calls to Codex's own MCP
  resource tools and a recovered stream reconnect remain valid. A repository
  call that a failed code-mode cell leaves unfinished counts as a failed attempt
  rather than discarding the completed review. An unconditional network-disabled real-CLI
  image gate guards CLI pin bumps. The fix requires both runtime images rebuilt and a fresh
  exact-pair canary; existing v3.1.0 tags and digests remain immutable.
- A Claude, OpenCode or Cursor reviewer that exited nonzero after printing a
  valid batch was admitted as a successful review. Every seat's nonzero launcher
  exit is now `model_error` (`AdapterExit`), whatever its stdout; the output is
  kept as an `exit` debug pair for diagnosis only. Codex already behaved this
  way, and its codec no longer repeats the check. The message names Claude's
  terminal error, such as a provider or auth failure. Once a Codex stream has
  started it reads `Codex exited N; reviewer output is not usable`, because
  Codex stderr can then carry model or tool text; before any output it keeps
  the launcher's own stderr.
- Codex's repository tool server reported unreadable files and directories,
  including failures swallowed by its file-type checks, as ordinary tool
  results, so a Codex review that could read nothing was admitted. Permission,
  I/O and other filesystem failures are now server errors that Codex records as
  failed calls; missing paths stay tool-reported. A search that returned no
  matches after an I/O error fails the same way. A search that found matches despite
  unreadable paths returns them with a
  `[search incomplete: some paths could not be read]` notice, including one
  stopped at the output cap. An invalid pattern is reported as
  `invalid search pattern`, decided by rechecking the pattern alone so that
  repository paths in rg's errors never affect the result. The Codex image gate adds verified
  read and search faults.
- A Claude review whose repository reads all failed was admitted. A `Read` that
  hit `EACCES` returned `is_error: true` to the model, the CLI still exited 0
  with a valid answer, and the runner recorded `success`. The Claude codec now
  matches each `Read`, `Grep` and `Glob` call to the CLI's own result and its
  terminal `permission_denials`. A run whose repository calls all failed, ended
  without a result, or returned an unrecognized error is `model_error`. A
  missing file, a `Grep` or `Glob` on a missing path, a no-match search, a
  pattern rg rejects before searching, an `InputValidationError`, or the CLI's
  refusal of a path outside the review root stays usable, as does one
  successful call among failures. A refusal inside the review root fails. A
  review whose init inventory is missing or lacks its repository tools is
  `model_error`. Codex and Claude share the threshold. A new unconditional
  network-disabled Claude image gate checks reads, the verified fault and the
  benign cases on every CLI pin bump.
- An OpenCode review whose repository tools all failed was admitted. The client
  read only the final answer and discarded the session's tool parts. It now
  classifies every `read`, `grep` and `glob` part between the admitted prompt
  and the answer, across pages. It fails without emitting a batch when they all
  failed, ended unresolved, or reported an unrecognized error. Completed calls,
  refused outside paths and captured benign lookups, including `grep` and
  `glob` on a missing directory, stay usable. An unreadable directory fails. The OpenCode
  image gate adds benign cases and a verified unreadable-file fault that the
  session survives. OpenCode reports a failing rg as an empty grep, so that case
  stays covered by the existing rg-execution gate rather than by tool health.
- The Candidate Canary now requires a verified repository read from Claude,
  Codex and OpenCode, not only Codex. Each seat writes its own
  `canary/<reviewer>-repo-read.json` witness from its admitted transport. The
  collectors accept only a seat's own review job's witness, and both the panel
  validator and the release checker require all three. Cursor's coverage is
  reported as `unverified`. The canary-only controls are renamed
  `AI_REVIEW_CANARY_PLATFORM` and `AI_REVIEW_CANARY_REVIEWER_IMAGE`. They are set
  only by the generated canary jobs, which roll together with the image.

### Changed

- Upgrade reviewer CLIs to Claude Code 2.1.332, Codex 0.172.0 and OpenCode
  (`@opencode/cli`) 2.4.2. Refresh the Python base, Node builder and Debian
  image digests, PyYAML to 6.0.4, certifi to 2026.11.20 and charset-normalizer
  to 3.5.3; Ruff to 0.17.6, types-PyYAML to 6.0.12.20261122 and zizmor to
  1.33.1 for contributors.
- `make quality` now also runs `ruff format --check`. The Python sources were
  reformatted once with the pinned Ruff, with no behavior change, so formatting
  stays consistent from here on.
- GitLab prepare snapshots an isolated checkout of the selected MR source commit
  using locally available Git objects, and rechecks its identity and the API
  revision before publishing inputs. Stale detached runs and unavailable source
  objects fail before reviewer work. Synthetic merge trees and unrelated runner
  files are never substituted for the source tree. Prepare disables inherited
  caches, and its template defaults disable runner LFS hydration and submodule
  initialization unless a higher-precedence CI/CD variable overrides them;
  snapshots always contain committed LFS pointers and superproject files. Repository conversion attributes do not
  change committed line endings, encodings, or identifiers. Source-ref recovery
  advice applies only to checkout and revision-binding failures. These defaults
  require a new image/template pair; no network fetch or extra credential path is
  introduced.
- GitHub and GitLab prepare reject output-directory symlinks and checkout-owned
  symlinked parents before cleanup or publication, preventing repository content
  from redirecting trusted writes. Host aliases for workspace and external scratch
  paths are allowed. Explicit output-directory symlinks remain supported by local
  bundle preparation.
- Trusted GitLab Python launches and the reviewer wrapper use safe-path mode.
  The wrapper change takes effect with the rebuilt images, alongside the matching
  template revision.
- Prepare fails with the `missing-ledger-repair` error when older bot review
  threads exist without a ledger, before any reviewer runs. Posting already
  refused this history and keeps its check; a clean first run and a retry of an
  interrupted first publication on the same revision are unaffected. When no
  ledger loads, prepare now also lists the change's review threads. GitLab
  prepare shares post's per-MR resource group so an unfinished first publication
  cannot be mistaken for lost state.
- Production model recommendations (reviewed 2026-11-15): Budget is Haiku 5.5 /
  `xhigh`, GPT-6.1 Terra / `high`, Gemini 4 Hydrogen / `medium` and Composer 2.5;
  Value / Balance is Sonnet 5.5 / `high`, GPT-6.1 Sol / `high`, Gemini 4 Hydrogen
  / `high` and Grok 4.7 medium. The MiMo profiles are no longer recommended.
  Shipped defaults are unchanged.

### Removed

- Release publication accepts tags from `v3.0.0` on. The copied-template checks
  kept for retrying 2.1.x publication (COMPAT-010) are removed; `v2.1.0` is
  published and is never republished.

### Upgrade

Take the base image, reviewer image and canonical template together: GitHub
callers re-pin the reusable workflow to the release commit, and GitLab
deployments copy `ai-review/ci/review.gitlab-ci.yml` from `v3.1.1` unchanged.
The Codex repository-read fix lives in the images, so pinning only the template
does not restore Codex reads. Prepare can now stop before any reviewer runs:
older bot review threads without a ledger report `missing-ledger-repair` (see
the [repair procedure](docs/operations.md#missing-ledger-repair)), and a stale
detached GitLab run or a symlinked output directory fails early.

### Known limitations

Cursor's repository reads are reported as `unverified`: only Claude, Codex and
OpenCode reads are witnessed by the canary and rejected when they all fail.
Cursor remains outside the default roster, and its runtime deny policy is still
unproven live. GitLab source snapshots are live-tested only on detached merge
request pipelines; web/API pipelines, merged results, merge trains and runner
LFS/submodule setup are not. The other
[carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks.

## [3.1.0] - 2026-11-15

### Added

- `/ai-review refuted` records a maintainer's rejection of a finding's validity,
  distinct from accepted-risk `wontfix`. It resolves and retains the matching
  finding until a later authorized command, and carries `refuted` into settled
  review and critique history. Existing `wontfix` records are unchanged.
- GitHub and GitLab lifecycle canaries exercise refuting, an unchanged rerun,
  and reopening the same thread.

### Changed

- Upgrade reviewer CLIs to Claude Code 2.1.325, Codex 0.169.0 and OpenCode
  (`@opencode/cli`) 2.3.0. Refresh the Python base image digest, Node builder
  to 26.13.1, Ruff to 0.17.5 and types-PyYAML to 6.0.12.20261113.

### Upgrade

Ship all `refuted` changes together. After a `refuted` command has been posted,
rollback to an older image requires converting affected dispositions to `wontfix`
while still on new images and verifying the exact rollback image; follow the
[rollback procedure](docs/operations.md#rollback-after-refuted-has-been-used).

### Known limitations

The [carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks and Cursor's runtime deny policy.
Cursor remains outside the default roster.

## [3.0.1] - 2026-11-07

### Changed

- Migrate the OpenCode seat from `opencode-ai@1.19.5` to `@opencode/cli@2.2.6`.
  Both stages use a private authenticated v2 session and return final-answer JSON
  through the existing extractor and schema validation. V2 removes generation-time
  schema enforcement; public finding/critique schemas and model/effort settings
  remain unchanged. The workspace is beneath isolated HOME, with explicit
  external-directory denial, a fresh Git boundary and disabled ancestor project
  configuration discovery. Malformed-answer diagnostics keep a bounded preview,
  redacted before clipping. Offline image probes now cover both stages and the
  v2 isolation/failure paths.
- Omit OpenCode v2's `.agents` project directory from prepared snapshots at every
  depth, alongside the other reviewer agent files, so repository content cannot
  supply OpenCode instructions or configuration.
- The reviewer image build checks that the locked OpenCode binary still embeds
  the release name and archive checksum pinned in `ripgrep.pin`, and fails with
  an investigate diagnostic on drift. An OpenCode bump no longer needs a
  `ripgrep.pin` change while OpenCode keeps fetching the pinned release.
- Upgraded reviewer CLIs to Claude Code 2.1.319, Codex 0.167.0 and OpenCode
  (`@opencode/cli`) 2.2.6; Cursor Agent is unchanged. Refreshed the Python,
  Node 26.13.0 builder and Debian base image digests, pip to 26.3, and
  the development tools Ruff 0.17.4, zizmor 1.32.0 and types-PyYAML
  6.0.12.20261103. OpenCode remains paired with ripgrep 15.1.0.

### Fixed

- Omit `.gitignore` files from prepared snapshots at every depth so OpenCode's
  isolated Git worktree cannot silently hide reviewed files from search. Changes
  to those files remain visible in the review diff.

## [3.0.0] - 2026-11-01

### Upgrade

Follow the [3.0 upgrade](docs/operations.md#upgrade-to-30): pause reviews,
migrate state to v2 offline, remove retired configuration, then adopt the
SHA-pinned GitHub reusable caller or protected GitLab direct include together
with both 3.0 images. A rollback restores the saved deployment and v1 state
together.

### Changed

- Read Cursor's final text output rather than its aggregated JSON result.
  Intermediate answer drafts can no longer make an otherwise valid final batch
  ambiguous; conflicting JSON roots in the final answer still fail validation.

- Breaking: remove severity downgrading (S11). Delete the entire `critique` YAML
  section, including `critique.allow_severity_downgrade`. Critics' severity
  suggestions remain informational dissent; final severity, independent support,
  noise demotion and absence-based resolution retain their existing rules.
- Breaking: new inline comments use a single line (S15), with spanning ranges
  shown in their body. Delete `posting.inline_multiline`; failed creates go
  directly to summary fallback. Old/new/context sides, historical multiline
  threads, human commands and thread identity remain supported; existing comment
  positions do not move.
- Inline markers stop writing the unused zero `source=` attribute. Historical
  markers remain readable and marker-only differences do not force thread edits.
  The shorter marker frees visible-body space near the platform limit, so some
  previously truncated bodies may refresh once. Rollback to 2.0.3 is no longer
  supported; rolling back state to 2.1.x requires the saved v1 exports.

- Simplify artifact contract tests (S12): remove the reflection-based schema/type
  comparator and test concrete production output and malformed admission instead.
  JSON schemas retain wire-contract authority; production types remain internal
  annotations.

- Breaking: each `finding_batch.v2` and `critique_batch.v2` is the complete
  execution outcome (S06), with timing and bounded redacted diagnostics. Status
  JSON mirrors, `adapter_status.v1` and consensus `--status-dir` are removed;
  `out/status/` keeps only diagnostic text. Accepted counts and review eligibility
  are derived from the payload rather than stored. Pooling and consensus share
  admission that binds every present outcome, including failures, to its filename,
  registry seat and exact run/config. Missing outcomes degrade health; malformed
  or misbound present outcomes fail integrity validation. `batch_missing` is
  removed from unreleased `consensus.v3`. Upgrade both images and canonical
  invocations together and generate fresh artifacts from prepare.
  Publication/state and eligibility policy are unchanged.

- Breaking: configuration moves to `review_config.v4` (S04). Prepare resolves
  shipped defaults, sparse custom reviewer settings and operator overrides once;
  downstream stages validate the complete manifest configuration without reading
  YAML or reapplying environment overrides. Consensus and post no longer accept
  `--config`. One blind critique round, all supported inline sides, FYI summary
  placement, stale-head protection and external-fork secret refusal are
  unconditional. Delete their old YAML switches and `AI_REVIEW_CRITIQUE_ENABLED`;
  unsupported keys and `AI_REVIEW_` variables receive generic migration errors.
  Per-version removal tables and environment tombstones are deleted. Explicit
  `effort: null` or the existing `unset` environment value clears inherited
  effort. Absence-based resolution is unchanged. Upgrade the canonical
  workflow/include and both images together and run fresh artifacts from prepare;
  see the [configuration migration](docs/configuration.md#migrate-to-30).
- Breaking: GitLab supports protected direct includes only (N02). The child stage
  wrapper and `parent_pipeline` rules are removed; replace the trigger job with a
  top-level include and retain the `ai_review` stage before upgrading. The trust
  auditor no longer takes `--mode`. Protect the CI composition and restrict
  pipeline variables as described in the [GitLab installation
  guide](docs/getting-started/gitlab.md). Panel, lifecycle and hostile canaries
  run in the MR pipeline itself.
- Breaking: GitHub consumers call `.github/workflows/ai-review-reusable.yml` at a
  reviewed release SHA (N03). The copied canonical template and synchronization
  tooling are deleted; this repository uses a small same-commit caller. Caller
  Actions variables remain the configuration source, and secrets are inherited or
  passed by name. Optional required checks change from `post` to `ai-review /
  post` with the documented caller. The canary runs through the caller and
  reusable workflow; historical 2.1 publication retries retain their original
  byte-parity check. See the [GitHub installation
  guide](docs/getting-started/github.md).
- Breaking: state v2 lives inside the bot's summary comment (S14/N04). An explicit
  offline converter, `scripts/migrate_state_v2.py`, preserves thread IDs and human
  dispositions from exported v1 notes; pause reviews, apply its emitted update,
  and remove the obsolete state note before switching images. Runtime rejects v1,
  corrupt, duplicate and inaccessible state. The wrapper checksum,
  self-referential `state_note_id`, unread history, candidate/title/symbol
  aliases, unread `remap_status` and legacy `drop` state decisions are removed.
  Checksum, load-error, marker-recovery, per-status retention and
  `max_state_bytes` controls are removed (the platform comment limit bounds the
  ledger); active records and human dispositions are preserved, with a fixed tail
  of five automatically resolved records. Matching uses issue IDs, source finding
  IDs and path/category/context hashes. Posting uses each current group's prepared
  anchor instead of fetching another diff and remapping old coordinates (N14).
  Same-revision bot-thread reconciliation recovers from interrupted publication
  for current finding/command identities, or all eligible open roots when no
  ledger exists. GitHub checks thread resolution before reuse so resurfaced
  compacted findings stay visible. Compacted, absent roots are not re-imported.
  State is validated before writing, supported returned thread-ID sizes are
  reserved before publication, and GitHub repository renames/transfers refresh the
  stored slug on load. See the state migration and missing-ledger repair in
  `docs/operations.md`.
- Breaking: reviewers author compact `location` ranges and finding content;
  trusted finalization derives paths, line codes, context hashes, fingerprints and
  finding IDs from the prepared diff (S05). Critiques use short pool-local IDs
  such as `F001`, resolved against the exact run/config/critic-bound pool held in
  runner memory. Unknown IDs fail the critique batch. Numeric `confidence` is
  removed from findings and critiques; severity, stable finding IDs and content
  determine caps and representatives. Every candidate is validated before the cap,
  so malformed and cap-omitted findings have separate counts in the existing
  run-health report. `finding_batch.v2`, `critique_batch.v2` and
  `pooled_findings.v2` replace v1; generate fresh artifacts with one image pair
  instead of replaying old ones.
- Breaking: consensus uses only this run's evidence (N11). `consensus.v3` assigns
  signature-derived issue IDs and removes `issue_id_source`, `state_match`,
  `group.body_hash`, the `drop` decision and `summary.drop_count`; `run_health` is
  required. Prepare no longer writes `state_aliases.json`, and consensus no longer
  accepts `--state`. Posting alone matches the latest authenticated state,
  preserving historical thread IDs and human commands. Ambiguous or
  already-claimed matches use summary fallback without changing the reducer's
  decision or automatically resolving candidate threads. Re-run from prepare with
  one image pair; v2 consensus artifacts are rejected.
- Reviewer output is captured in private temporary files instead of memory and
  pump threads (S09). The runner checks a 32 MiB budget per stream every 100 ms
  and reports excess output as `model_error` with bounded, redacted stdout and
  stderr tails, preserving process-group cleanup and stage timeouts. After
  normal completion, job logs show only the final 4,000 redacted stderr
  characters. The internal `AI_REVIEW_STREAM_ADAPTER_LOGS` switch is removed;
  bounded, redacted parse and timeout artifacts remain available. Diagnostics
  redact complete secret spans before truncation, including multiline keys.
  Unicode secret values and control-character whitespace remain masked across
  tail boundaries. Incomplete private-key blocks are redacted through
  end-of-file, and repeated malformed PEM or JWT prefixes are scanned without
  quadratic rescans, keeping timeout diagnostics responsive. Rendered findings
  may keep prose after a standalone backtick-quoted PEM header; key blocks and
  recognizable key payloads after it stay masked. Output-limit log tails
  neutralize GitHub Actions workflow commands on every diagnostic line.
  The CLI restores normal child reaping when `SIGCHLD` was inherited as ignored;
  process-group cleanup retains the leader PID until signalling, preventing ID
  reuse races.
- Input preparation resolves GitHub revision metadata through the platform
  client and checks the revision before collection and manifest publication
  (N17). The workflow's JavaScript resolver is removed; automatic runs check out
  their event SHA and manual runs pass the checked-out PR head SHA for validation
  against the API, including on the currently pinned image. Prepare uses
  `python -P` with the trusted image's import path to prevent checkout packages
  from running before the fork check. Forks remain refused before input
  collection. The manifest no longer writes the unread `diff_sha256` and
  `repo_snapshot_sha256` fields; effective-config and whole-manifest bindings
  remain.
- Configuration is resolved into frozen typed settings and shared through each
  runtime stage (N05). Defaults are centralized, and prepare no longer loads the
  configuration twice. The public YAML options and environment-drift checks
  remain; omitted defaults are now explicit in the manifest's effective config.
  Invalid integer settings report configuration errors naming the full setting
  path, including limits, state retention, and reviewer finding caps.
- Reviewer workspace, isolated-home, environment, CLI argument and schema setup
  is declared in the trusted registry and shared in Python (N08). Claude now has
  an isolated home, and its image-build probes use the runtime invocation. The
  remaining shell adapters only check prerequisites and invoke their CLI.
- Mock reviews and critiques are selected only by the Python runner with
  `AI_REVIEW_LOCAL_MOCK=1` and `AI_REVIEW_ALLOW_LOCAL_MOCK=true` (S03).
  Real adapters always fail on a missing CLI or credential. The shell and
  OpenCode mock fallback paths, per-seat `AI_REVIEW_REQUIRE_REAL_*` controls,
  and refusal-text matching are removed; deterministic canary scenarios and
  artifact formats remain the same.
- Reviewer output parsing now uses the codec declared in the trusted reviewer
  registry (N06). The retired OpenCode CLI stream formats and stage inference
  are removed. Current answer-text fallbacks and versioned batch artifacts are
  unchanged; adapter mocks emit the selected reviewer's transport format.
- The runner launches the OpenCode seat as `python -m ai_review.opencode_client`
  under its own interpreter, and `adapters/opencode.sh` is deleted (N07). The
  OpenCode server's environment now carries only its own settings, and an image
  that shipped a pinned `opencode` but lost it fails instead of falling back to
  the mock. The runner also pins every seat's `PYTHONPATH` to its own package
  instead of forwarding the ambient value. Configuration, prompts, requests and
  output are unchanged.

### Known limitations

The live GitHub fork-skip check remains pending: no separate authorized namespace
was available for a temporary fork of the demo. Same-repository automatic/manual
caller verification does not establish fork behavior; the canonical fork guard
continues to have regression coverage.

The GitLab hostile campaign uses an unprotected in-project source rather than a
fork. Cursor's deny policy has invocation coverage but no live hostile permission
probe, so Cursor remains outside the default roster. The uniform mock does not
exercise below-quorum FYI, unmappable inline fallback, majority-noise demotion or
invalid-location loss live; regression tests cover these paths. Live truncation,
platform-visible comment re-anchoring and the symlink containment variant remain
outside this release's evidence. Non-default effort routes beyond the configured
Codex `medium` external-caller check remain unproven. Updating a
thread body does not move its original platform diff position.

## [2.1.0] - 2026-10-19

### Added

- Review health in the summary comment (SPEC-66). Every published run now
  creates or refreshes the summary comment, including a clean run with no
  findings. Its first section shows a `full`, `degraded` or `re-run recommended`
  grade, the completed review and critique jobs, panel-wide finding counts, each
  failed job with its redacted error, and one action line. Collapsed run details
  give each job's model, effort, outcome and duration. A failed panel is still
  not published; the consensus job log now prints the same health report
  before exiting 3. Consensus reads the adapter status files through a new
  `--status-dir` argument, which both canonical templates pass, and writes the
  record as `run_health`, an optional property of `consensus.v2`. Health never
  changes a decision, `panel_status` or an exit code. Post refuses a consensus
  artifact without `run_health`, which means one from an earlier release. Each
  existing summary comment is refreshed once on the next run.

### Changed

- Inline threads hash only their rendered text (N12), as the summary comment
  already did. The marker's `source=` is no longer read and is written as 64
  zeros, so 2.0.3 can still read 2.1.0 markers after a rollback; markers with
  or without it remain valid. Each existing bot-authored inline thread surfaced on
  its next run is edited once in place, with the same issue ID and state record;
  its visible text is unchanged. `group.body_hash` in `consensus.json` is now
  always 64 zeros: posting computes the hash from the body it publishes, and the
  field is removed in `consensus.v3`.
- Consensus no longer re-checks values the adapter runner computes: a finding
  batch's counts, its `usable_for_resolution` flag, and its `model` (N15). The
  schema still bounds the counts, and the config-digest binding covers the
  model. A critique whose `duplicate_of_source_finding_id` names no finding in
  the run now counts as a `dispute`, like any other unusable duplicate link,
  instead of failing consensus.
- Contributor tooling: Renovate keeps the npm, Python, image-digest and action
  pins current, and `make quality` runs zizmor's pinning audits over the GitHub
  Actions workflows. The in-repo pin checker keeps only the checks neither tool
  makes, and now requires every Dockerfile `FROM` to be digest-pinned. Nothing
  changes for consumers.
- Release process ([ADR-0004](docs/decisions/0004-simplified-release-process.md)):
  a release is the SSH-signed tag whose canonical templates pin both images by
  digest, published only after a cited Candidate Canary run on those digests is
  verified. The release body is the version's CHANGELOG section followed by its
  identity: runtime source, release commit, both image references, the canary
  verdicts, and the `gh attestation verify` command. Releases no longer attach a
  release manifest or checksum asset, `release/<version>.md` notes and
  `release/release-inputs.json` are no longer published, and tags carry a
  `Canary-run:` trailer instead of `Release-manifest-sha256`. Releases up to 2.0.3
  are unchanged. The generated evidence records are gone from `docs/evidence/`;
  each earlier release's records remain at its tag.
- Upgraded reviewer CLIs to Claude Code 2.1.303, Codex 0.163.0, OpenCode
  1.19.3, and Cursor Agent 2026.10.18-ea085cb; refreshed the Python, Node builder
  and Debian base image digests, Node to 26.12.0, certifi to 2026.10.18, rpds-py
  to 2026.9.1, and Ruff to 0.17.1. OpenCode remains paired with its expected
  ripgrep 15.1.0.

## [2.0.3] - 2026-10-18

### Changed

- The default Claude seat is now `anthropic/claude-haiku-5.5` with effort `low`,
  instead of `anthropic/claude-haiku-4.5` with `medium`. The default OpenCode
  seat is now `deepseek/deepseek-v4.1-flash-1017` with effort `low`, instead of
  `xiaomi/mimo-v2.6-flash` with no effort. Deployments that set
  `AI_REVIEW_<REVIEWER>_MODEL` or `AI_REVIEW_<REVIEWER>_EFFORT` keep their
  overrides.
- A finding that a majority of independent critics call noise is now listed
  under the summary's advisory (FYI) findings, marked
  `marked noise by N independent critics`, instead of disappearing from the
  merge request. A noise vote no longer resolves an existing thread: the thread
  stays open with `last_decision: "fyi"` until the code changes or a maintainer
  resolves it. Consensus no longer emits `decision: "drop"`, and
  `summary.drop_count` is always `0`; both stay in `consensus.v2` for
  compatibility (SPEC-67).
- Every summary entry shows `Found by` with the sorted reviewers that reported
  it. Inline thread bodies are unchanged (SPEC-67).
- Review, critique, and post now check the effective config against the prepare
  manifest, as consensus already did. A job that sees different `AI_REVIEW_*`
  overrides fails before a provider call or platform client: review and critique
  write a `config_error` status with error class `EffectiveConfigMismatch`, and
  post exits 1 without writing `post_result.json` (SPEC-47).
- The effective-config digest now covers the whole validated configuration,
  including limits, state, security, and every posting setting, instead of a
  hand-picked subset. The manifest's `effective_config` carries that
  configuration, and mismatch messages name the differing top-level keys.
  Reviewer prompts omit it. The digest value changes once, so every job in a
  pipeline must run the same release.
- Review and critique prompts and rules now always come from the image's
  `prompts/` and `rules/`, not from directories beside the file that
  `AI_REVIEW_CONFIG` names. The shipped prompt text is unchanged (SPEC-47).
- Prepare now leaves reviewer agent files out of `repo_snapshot` at every
  depth: `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `.cursor/`,
  `.cursorrules`, `.cursorignore`, `.opencode/`, `opencode.json`,
  `opencode.jsonc`, and `tui.json`. Each reviewer adapter previously removed
  only the files its own CLI reads, so now no reviewer can read any of them.
  A symlink with one of these names, such as `CLAUDE.md` pointing at
  `AGENTS.md`, is left out instead of failing prepare. `repo_snapshot_sha256`
  changes for repositories that contain these files (N09).

### Deprecated

- The hardened mirrored GitLab child pipeline (`review-child.gitlab-ci.yml`,
  `pipeline_trust.py --mode child`) is deprecated and will be removed in the
  next major release. Its isolation holds only while merge-request authors
  cannot edit the consumer CI file. Use a direct include protected by an
  external CI configuration file or an `override_project_ci` policy, and
  restrict pipeline variables; see the
  [GitLab guide](docs/getting-started/gitlab.md#protect-the-ci-composition)
  (SPEC-43, COMPAT-004).

### Removed

- Prepare no longer writes `inputs/prompts/`, `inputs/rules/`, or
  `inputs/config.review.yaml`, and the manifest no longer carries
  `config_sha256` or `rules_sha256`. No stage read them: every stage loads its
  own configuration and is bound by `effective_config_sha256` (SPEC-47).
- State loading no longer decodes the `checksum=` state-note wrapper. No
  release ever wrote it; every release writes the `state_hash=` form, which is
  unchanged. A note in the old form is no longer a state-note candidate (S14).
- The base image, and therefore the reviewer image, no longer ships
  `/opt/README.md`, `/opt/ai-review/README.md`, `/opt/ai-review/ci/`,
  `/opt/ai-review/images/`, or `/opt/scripts/`. Nothing at review time read
  them. The pin files are mounted only into the build steps that read them,
  and the OpenCode preflight wrappers mount their drivers from the checkout
  (N20).
- The operator docs no longer describe upgrading from 0.4.x or the 1.0.0
  added-file defect fixed in 1.0.1. An installation still on 0.4.x should
  follow the 2.0.2 documentation. The 1.x to 2.0 upgrade guide is unchanged
  (N19).

### Fixed

- A finding that omits `confidence` is no longer dropped. Finalization sets it
  to `0.0`, the lowest valid value, so it can only lose tie-breaks, and writes
  one stderr line naming the seat and finding. A present but non-numeric or
  out-of-range `confidence` still drops the finding, and `finding_batch.v1` is
  unchanged (SPEC-41).
- Post refuses a consensus artifact whose `run_id`, `head_sha`, or
  `input_manifest_sha256` does not match the manifest in its inputs, before
  creating a platform client. A retried job or replay can no longer mutate
  threads under another run's result (SPEC-68 fix 3).
- Posting state no longer grows with every run, which could overflow it and
  make post exit 1 without publishing. State stops appending `run_history`,
  and the next write drops an existing one. Each alias family on a record keeps
  every value from the current run, newest first, plus older values up to 8 in
  all, instead of every value ever seen. The unread
  `candidate_issue_signatures` alias is written empty. The state schema is
  unchanged (N13, COMPAT-005).

- A finding whose match to earlier threads is ambiguous no longer lets post
  resolve those threads as absent. Its open candidate threads are marked stale
  with an ambiguous remap, and settled candidates keep their status (SPEC-68
  fix 1).
- Post reads and updates only the summary comment the bot authored. A note from
  another participant that carries the summary marker no longer makes post
  fail on an edit it cannot make, or report a stale summary as unchanged; it
  is ignored with a warning (SPEC-68 fix 2).
- Custom configurations that omit inline posting settings now use the documented
  defaults: multiline comments enabled and all three diff sides allowed. FYI
  findings default to the summary comment, and unsupported `posting.fyi_mode`
  values are rejected instead of silently discarding findings (SPEC-68 fix 4).
  To keep the previous inline behaviour, set `posting.v1_inline_sides: [new]` and
  `posting.inline_multiline: false`. Remove an unsupported `posting.fyi_mode`
  setting or set it to `summary_comment`. Invalid inline setting types, including
  explicit nulls, and unknown inline sides are rejected during config validation.

## [2.0.2] - 2026-10-04

### Changed

- Refreshed reviewer defaults to GPT-6 Luna / `low`, MiMo-V2.6-Flash with
  absent effort, and Composer 2.5 for the disabled Cursor seat; Claude Haiku 4.5 /
  `medium` is unchanged and Cursor `auto` remains supported. Model-only overrides
  inherit YAML effort, including Codex's `low`. Claude, Codex, and OpenCode effort
  environment overrides now accept `unset` to clear YAML effort. When upgrading
  to MiMo, remove or blank stale OpenCode effort overrides, or explicitly clear
  them with `AI_REVIEW_OPENCODE_EFFORT=unset`.
- Upgraded reviewer CLIs to Claude Code 2.1.289, Codex 0.160.0, OpenCode
  1.18.34, and Cursor Agent 2026.10.01-e373342; refreshed Python to 3.14.8,
  charset-normalizer to 3.5.2, mypy to 2.4.0, and Ruff to 0.16.10. OpenCode
  remains paired with its expected ripgrep 15.1.0.
- Simplified finding grouping while preserving the existing deterministic
  consensus contract and golden output; simplified documentation checks and
  packaged smoke loading.
- Retained the 2.0 artifact contracts (`finding_batch.v1`, `critique_batch.v1`,
  `consensus.v2`, and the previous pool and model-authoring formats). The
  unreleased S05 cutover and its follow-up are reverted for this compatible patch;
  config and persisted-state versions remain unchanged. S05 is deferred to
  separately planned major-release work, and SPEC-41 remains open: findings that
  omit required confidence can still be discarded without a posted loss notice.
- Hardened release validation, source-bound evidence, signed-tag publication,
  release-note preservation, and GitLab template pin validation.

## [2.0.1] - 2026-10-02

### Added

- Documentation checks report missing concrete repository paths and test
  definitions with file and line. Proposed specs retain link checks; historical
  references use an explicit same-line marker.
- Pushing a signed release tag triggers publication after verifying its signer,
  reachability from `main`, and the rebuilt manifest against the checksum in the
  signed certificate. CI uploads the final notes and both manifest assets.
- `make release-repin`, `release-finalize`, `release-manifest`, and
  `release-open-next` prepare a single release PR, validate its evidence and
  source bindings, generate the external certificate assets, and reset the next
  draft. They reuse the canary loader and existing release validators; signing
  stays local.
- The Candidate Canary takes a `campaigns` input and gains a zero-token
  `lifecycle` campaign that drives the GitHub mock Chain B end to end: create on an
  added file, unchanged rerun, in-place body change, `wontfix` with persistence,
  reopen, stale-head no-op, and a `blocker` thread leaving the pull request
  mergeable. The `wontfix` step fails on any `post_result` warning, so an expired
  resolve token is caught (SPEC-61).
- The lifecycle campaign also runs on GitLab, in the hardened child topology, on a
  temporary mock-mode template branch. The scenario switches through a temporary
  `AI_REVIEW_MOCK_SCENARIO` project variable that cleanup deletes. Both platforms
  share one fixture and one set of reviewer-artifact and saved-`wontfix` checks.
- A zero-token `hostile` canary campaign automates the GitLab hostile-MR probe on
  an unprotected demo branch. It checks credential withholding (presence only),
  fail-closed prepare, unconsumed forged publication artifacts, and the trust
  auditor's verdicts. The known image substitution is recorded, not asserted
  (SPEC-43). The default campaign selection is now `panel,lifecycle,hostile`.
- `make evidence-records RUN=<canary run id>` writes the canary panel, both
  lifecycle, and hostile-MR evidence records from one run's redacted summaries,
  with the `Release-*` binding and a leak scan. It refuses when the summaries
  disagree on the candidate, a campaign failed or is incomplete, or
  `verify-candidate` did not succeed (SPEC-61).
- `make demo-preflight`: a read-only check of both demo consumers before a live
  campaign. It reports required status checks, sticky mock or retired variables,
  manual mode, a roster without Cursor, missing or unprotected credentials, and an
  aging GitHub resolve token (SPEC-61).

### Changed

- The trust auditor no longer reserves the retired `ai_review_gate` job name
  after the gate-free 2.0.0 release (COMPAT-005). Current shipped jobs remain
  reserved against consumer overrides.
- Evidence waivers state their reason once. A waived record carries only
  `Release-evidence-waived: registered`, and the reason lives only in
  `verification.evidence_waivers`; waived records no longer carry `Release-*`
  bindings. `check_release_inputs.py` rejects a waiver line that restates a
  reason. The `release_inputs` schema and the manifest are unchanged (SPEC-61).

### Fixed

- GitLab canary GET requests retry bounded transport timeouts before failing, so
  a transient polling timeout does not prematurely clean up a running campaign.
  Mutating requests are not replayed after ambiguous transport failures.
- Failed thread resolutions and reopenings make `post` report `partial_failed`
  and exit nonzero. The prior state and disposition are retained for a retry,
  including failed reopen commands (SPEC-64).
- The hostile canary reads GitLab job logs after stripping each line's timestamp,
  stream marker, and colors. Comparing raw lines reported every
  credential as `unknown` and failed run 36855687237, although the trace showed
  all three withheld.
- The GitLab canary campaigns protect their demo branch name before pushing it
  and wait until GitLab reports it protected before opening the merge request.
  Protecting after the push raced GitLab's protection cache, so a lifecycle
  campaign could start its first pipeline without the protected `GITLAB_TOKEN`
  (run 36684239922).

## [2.0.0] - 2026-09-27

### Added

- Added a protected, manually approved candidate canary that verifies
  source-bound image identity and provenance, then runs one four-reviewer
  review-and-critique campaign on each public GitHub and GitLab demo consumer.
  It retains only redacted status and cleanup summaries.
- The packaged image smoke suite now discovers and imports every shipped
  `ai_review` module while retaining its exact declared smoke cases, runtime
  files, fixtures, and CLI entry points.

### Changed

- Upgraded reviewer CLIs to Claude Code 2.1.283, Codex 0.157.1, OpenCode
  1.18.32, and Cursor Agent 2026.09.26-dd393fe; refreshed Python packages and
  GitHub Actions. Images and contributor tooling now target Python 3.14 and
  Node 26 on Debian Trixie, with pinned pip; the reviewer image no longer
  ships Node, npm, or npx. OpenCode retains its upstream-compatible ripgrep
  15.1.0. The reviewer image is smaller: it drops CLI copies and runtimes
  unused on Linux, with build guards that fail if a pin starts needing them,
  and keeps build-probe state such as Claude install IDs out of image layers.

- Findings are informational and surface on two independent reviewer identities
  across review and critique. Ambiguous state matches outrank majority-noise
  drops, dissent remains visible, and panel status reports execution health only.
- `render-body.v4` uses a `Support:` footer, prioritizes dissent before supporting
  detail during truncation, and leaves merge decisions to maintainers. State
  recovery reads only the hidden `ai-review:v1` marker, which is unchanged, so
  threads written by 1.0.x remain recoverable without a legacy footer parser.
- `post` is the terminal publication-health job: success and stale-head no-ops
  exit zero; publication failures exit nonzero; finding severity never changes
  mergeability.
- The configuration authority is `review_config.v3`, with one three-or-four-seat
  roster, fixed trusted adapter/credential/endpoint routes, independently bounded
  review and critique timeouts, and strict rejection of retired overrides. A
  `review_config.v1` or `v2` document is rejected once, before key validation,
  with the complete list of removed keys, so a 1.x configuration reaches the
  migration message instead of its first removed top-level key.
- Images are tagged `2.0-<runtime source>`. The tag series is one constant in the
  release tooling, checked against the publish workflow.
- The GitLab missing-token error no longer names the retired
  `GITLAB_READ_TOKEN`/`GITLAB_WRITE_TOKEN` split (COMPAT-003 removed); it still
  fails loudly when `GITLAB_TOKEN` is absent.
- Cursor is a supported peer seat, selected explicitly because it introduces a
  second credential and egress destination. `auto` remains a valid model selector.
- Image publication uses the curated packaged smoke suite instead of a mounted
  checkout test subset; `make test` now requires pytest, installed workflow parity
  has one shared implementation, and internal orchestration was decomposed along
  the existing architecture boundaries without changing public entry points.
- Input preparation now uses one private bound-revision pipeline for limits,
  immutable inputs, hashes, state projections, final revision revalidation, and
  manifest writing. GitHub's three SHA checks, GitLab's re-fetch check and
  fork-secret refusal, local behavior, public artifacts, and CLI output remain
  unchanged.
- GitLab review and critique use one four-seat parallel matrix apiece. Critique
  depends on the complete review matrix; consensus depends on review and
  optionally on aggregate critique without combining optional needs with
  `needs:parallel:matrix`.
- Consensus-policy and critique-reduction coverage now lives in one parameterized
  reducer suite. `consensus_policy.py` remains fully covered and
  `critique.py` remains at least 97% covered.
- Adapter output normalization now decodes one layer of stringified whole arrays
  and stringified object items at the shared stage-aware boundary. It preserves
  duplicate-key rejection, copy-on-write identity, fail-closed schema validation,
  and emits one redacted replaced-string count.
- Documentation validation retains repository-specific configuration, example,
  release-state, and tagged-note contracts. CI additionally runs pinned Lychee
  0.24.2 offline over current Markdown, excluding tagged release notes and
  including drafts.
- Architecture, release, platform, and canary guidance was consolidated; paused
  plans and the obsolete pipeline walkthrough moved under excluded top-level
  `archive/`.

### Removed

- Removed the merge-gate jobs, schemas, CLI, and artifact path; obsolete
  configuration dimensions; the never-running Cursor permission smoke; redundant
  release-input hashes and historical snapshots; and unused internal surfaces.
- Removed the OpenCode-only structured-output decoder, bespoke general Markdown
  path/anchor parser and parser-only tests, obsolete package narration, empty
  history indexes, and completed or superseded SPEC-20, SPEC-22, SPEC-49, and
  SPEC-53 documents.
- Removed duplicated reducer test modules after mapping their unique cases into
  `test_consensus_reducer.py`.

### Fixed

- The GitHub Candidate Canary executes the review panel once per campaign.
  Opening its demo pull request already starts a review run, and the canary
  also dispatched one, so the panel ran and was billed twice whenever the demo
  had `AI_REVIEW_MANUAL` unset or `false`. The canary's workflow copy now pins
  the automatic pull request run on, and the canary collects that run without
  dispatching.
- A critic that miscopies a pooled finding id no longer fails the whole run.
  Critique finalization now drops a critique whose well-formed target or
  `duplicate_of` id is not in the pool that critic was shown, and logs one
  redacted line. Before, the critique reached consensus, which rejects any
  unknown target as forged evidence and exited 3. The 2.0.0 candidate canary hit
  this when a critic displaced three characters of a 64-hex id. A missing or
  malformed id still fails the batch closed, and consensus keeps its integrity
  check for forged artifacts.

### Migration

| Previous surface | Current action |
|---|---|
| `review_config.v1` (every 1.x release) or `review_config.v2` | Use `review_config.v3`; delete `severity_policy`, `merge_gate`, `state.backend`, semantic-grouping, adapter/credential restatements, obsolete critique/quorum/cap keys, and per-reviewer enable variables. Configure at least three seats with `AI_REVIEW_REVIEWERS`. |
| `consensus.v1` | Use `consensus.v2`; consume independent support and informational decisions rather than removed merge-blocking and vote-count fields. |
| `render-body.v3` | No action. Existing threads keep their hidden marker and receive one cosmetic update to the `render-body.v4` `Support:` footer. |
| `code_tribunal.release_inputs.v1` | Use v2 and delete the redundant `hashes` object. |
| Required `gate` / `ai_review_gate` checks | Remove them from branch protection and consumers; `post` is the terminal publication-health job and findings never decide mergeability. |

## [1.0.2] - 2026-08-10

### Added

- All four reviewers are peer seats, selectable with one variable. `AI_REVIEW_REVIEWERS`
  takes a comma-separated roster (e.g. `AI_REVIEW_REVIEWERS=claude,codex,cursor`) that
  enables exactly the seats it names and disables the rest, so any of Claude, Codex,
  OpenCode, and Cursor may sit out — none is structurally fixed. Previously Cursor was a
  documented "substitute" for OpenCode, swapped by keeping two independent booleans in
  sync, which could silently produce a four-seat or two-seat panel. Unknown names,
  duplicates, and a single-seat roster are rejected at config load. The roster is part
  of the effective-config digest, so one scoped to only some pipeline jobs fails the
  cross-stage consistency check instead of producing a different panel per stage. The
  shipped default roster is unchanged (Claude, Codex, OpenCode); Cursor stays off by
  default for its separate egress destination, not because it ranks below the other seats.

### Changed

- Panel thresholds no longer have to be edited in lock-step with the reviewer set.
  `panel.min_successful_reviewers_for_blocking`, `…_for_resolution`, and
  `panel.quorum.votes_required` are now bounded by the *configured* reviewer count and
  take effect clamped to the *enabled* count. With the shipped values (`2`/`2`/`2`) this
  is a no-op at every supported panel size. Two consequences: a threshold above the
  configured count is now rejected as an authoring error where it previously only failed
  once the enabled count was too low, and clamping never drops a corroboration threshold
  below two — reducing the shipped configuration to a single enabled seat still fails
  loudly rather than self-approving. A configuration authored with one reviewer and
  matching thresholds of `1` remains valid.

- `AI_REVIEW_<REVIEWER>_ENABLED` is retired. `AI_REVIEW_REVIEWERS` is the sole
  environment-level panel selector; YAML `enabled` values remain the default when it is
  unset. The four old names are rejected with migration guidance rather than ignored,
  because repository and project variables outlive the templates that once read them.
  `CURSOR_API_KEY` is supplied only to the Cursor matrix entry — the workflow gates it
  on `matrix.reviewer == 'cursor'`, where it was previously placed in every reviewer job's
  environment whenever Cursor was enabled — and only when Cursor is on the roster.

  `AI_REVIEW_REVIEWERS` requires an image that ships roster support. An older pin ignores
  it and uses its packaged YAML defaults, so confirm both image pins before relying on a
  roster change.

### Fixed

- OpenCode structured batches no longer lose a finding when the schema transport
  returns an exact JSON-stringified object inside the `findings` or `critiques`
  array. The client decodes only one unambiguous object with duplicate-key
  rejection; prose, arrays, scalars, malformed JSON, and duplicate-key objects
  remain on the fail-closed path. This was found by the 1.0.2 real-provider release
  campaign and closed before the runtime and images were refrozen.

- The OpenCode reviewer can return a batch again. OpenCode injects a
  `StructuredOutput` tool when the session request carries
  `format: {"type":"json_schema", …}`, and its own prompt requires the model to call
  it — but the adapter's `"*": "deny"` permission wildcard covered that tool too, so
  it was filtered out of the tool list sent to the model. Every response was flagged
  `StructuredOutputError` and every review failed with zero findings. The tool is now
  allowed explicitly in both permission blocks; it returns the model's answer and has
  no filesystem or network reach, so the review boundary is unchanged. Verified in the
  built reviewer image against a loopback stub provider, with the adapter's own
  generated config and the sanitized review root: the tool is offered and the batch
  arrives through `info.structured`, and removing the rule reproduces the failure.

- An OpenCode server error is no longer unattributable. OpenCode answers an internal
  failure with `UnknownError`, "Check server logs for details", and a log `ref`, and
  writes the cause only to its own log file under `XDG_DATA_HOME` — which the adapter
  points into `out/.tmp`, so it was discarded with the run and the `ref` named a record
  nobody could read. The client now starts `serve` with `--print-logs --log-level INFO`
  and includes the captured server output in session and message request failures, so
  the cause travels with the error into the job log and the status artifact. The
  detail is read after the server is stopped and its log reader joined: OpenCode logs
  the ERROR line before it answers, and that log arrives on a pipe drained by another
  thread, so formatting it at the point of failure would race the reader and make the
  diagnosis depend on scheduling.

### Added

- A second OpenCode image preflight, `scripts/smoke_opencode_structured_output.sh`,
  runs the shipped adapter and client against a loopback stub provider inside the
  built reviewer image — the stub-provider follow-up SPEC-51 recorded as future work.
  It proves the reviewer is actually offered the `StructuredOutput` tool and that its
  batch survives the transport unchanged, and it carries its own negative control:
  removing only that permission must remove the tool and fail the run. It also closes
  the SPEC-51 canary gap that needed a live provider, forcing a real `grep` through
  the pinned ripgrep inside the sanitized review root and requiring a **non-empty**
  result, so a realpath-blinded reviewer cannot pass as error-free. Like the search
  probe it is a step in the image build job with no event condition, so it gates
  merge as well as publication, and it needs no provider secret.

### Changed

- The OpenCode reviewer now obtains its batch through OpenCode's structured-output
  transport: a pinned loopback `serve` client sends the stage schema as
  `format: {"type":"json_schema", …}` and emits the reviewer batch directly, so
  OpenCode no longer depends on the model volunteering a schema-conforming
  payload. See
  SPEC-50.

- Reviewer image pins are refreshed to OpenCode `1.18.12`, Claude Code
  `2.1.221`, Codex `0.146.0`, and Cursor Agent `2026.07.23-e383d2b` with its
  artifact SHA-256 recorded and verified against the published download.

### Security

- The OpenCode reviewer's filesystem reach is now bounded by its sanitized review
  root. OpenCode's `external_directory` permission is a key of its own, so the
  adapter's `"*": "deny"` tool wildcard never covered it and its default was
  `{"*": "ask"}` — in a headless reviewer, an approval request nobody can answer
  rather than a refusal. The adapter and the session client now deny it
  explicitly, and the image preflight reads the resolved permissions out of OpenCode's
  own resolver (`opencode --pure debug agent ai-reviewer`) against a config captured
  from a real adapter run, so a config that drifts or a default that changes fails the
  build. The preflight is a step in the image build job with no event condition, so it
  gates merge on pull requests as well as publication on main. `read`, `glob`, and
  `grep` remain allowed inside the root. See
  SPEC-51.

- The reviewer image ships a pinned, checksum-verified ripgrep on `PATH`, and a
  review-time ripgrep download now fails the review instead of producing postable
  findings — recognized as the server logs it, so the verdict does not depend on how
  much was logged afterwards. The diagnostic buffer stays bounded, which is why it
  cannot be what the check reads: a fetch early in a real review is evicted long
  before the session ends. OpenCode's `grep`/`glob` tools resolve `which("rg")` first and otherwise
  download ripgrep from GitHub releases at review time, verifying only that the
  response is non-empty; because the adapter gives each run a fresh `HOME`, that
  cache was always cold. No image previously installed ripgrep, so the tool had
  never worked — and a run with egress would have executed an unverified binary.
  `ripgrep.pin` records the extracted binary's digest as well as the tarball's, so
  what resolves on `PATH` is verified rather than only what was downloaded, and it
  names the `opencode-ai` version it belongs to so the two pins cannot drift apart.

- The OpenCode adapter resolves the pinned `opencode` and interpreter from
  `/usr/local/bin` before consulting the ambient `PATH`, and before the
  CLI-availability gate. Both are resolved before `env -i` and forwarded into it, so an
  ambient-first lookup let a binary earlier on the runner's `PATH` substitute itself
  for the pinned one — the substitution the fixed trusted `PATH` exists to prevent.
  Resolving by absolute path ahead of the gate also means a `PATH` without
  `/usr/local/bin` can no longer make the adapter reject a pinned binary that is
  present. When a pinned copy is expected but is missing from `/usr/local/bin` — evidenced
  by `/usr/local/lib/node_modules/opencode-ai` for `opencode` and by the packaged runtime
  install for the interpreter — the image is broken and the adapter now fails closed
  instead of running whatever is ambient. Both binaries carry that rule because both are
  forwarded into the fixed environment and executed there, so exempting one would move the
  substitution rather than prevent it. Where nothing was pinned there is nothing to prefer,
  so ambient resolution remains available for checkouts, dev machines, and the base image.

### Fixed

- Reasoning and tool parts are no longer read as answer text. A reviewer that
  wrote its findings only into its reasoning trace previously had that scratchpad
  scraped and rejected as `adapter output findings must be an array`, reporting a
  model outcome as malformed adapter output and yielding a zero-finding panel. A
  response with no answer part now fails as a model error that names the cause.

- Adapter output must now carry exactly one complete JSON root and no other JSON
  syntax. Previously a valid-looking payload was salvaged out of a response that
  also contained malformed JSON — `{"outer":{"findings":[]} BROKEN`,
  `{"a": nope} {"findings":[]}`, and `} prose {"findings":[]}` all yielded a
  batch the reviewer never nominated as its answer. Brace-free prose around the
  payload is still accepted, as are a simple bracketed label such as
  `[draft 1]` and an unmatched closer following a complete payload; prose that
  itself contains JSON syntax now fails closed with a schema error. The rule
  lives in one place (`ai_review.adapter_output`) and governs every adapter as
  well as the OpenCode text fallback.

- A parse or validation failure now also writes the complete redacted adapter
  stdout to `out/status/<stage>-<reviewer>-parse-raw-stdout.txt`, and the bounded
  preview keeps its newline structure. The previous preview elided the middle of
  the stream and collapsed its newlines, which is where a stream adapter's
  answer parts live.

- The runtime images no longer ship test code. `base.Dockerfile` copies only
  `ai-review/tests/fixtures`, which is all the preflight resolves paths from, and the
  build-time in-image test run is removed. Both CI preflights now bind-mount the
  checkout's tests into the built image, which still proves that exact image passes the
  suite — and proves it against the current tests rather than a frozen copy. A change
  to test *code* no longer alters image identity; fixtures still ship, so a fixture
  change does alter the image digest and remains part of the release binding.
- Release tags are signed with SSH from `v1.0.2` onward, verified against
  `.github/allowed_signers`. `v1.0.0` and `v1.0.1` are annotated but unsigned and are
  not being retagged.
### Removed

- `ai-review/ci/build-images.gitlab-ci.yml`, which built the product images from a
  GitLab mirror of this repository. No such project exists, no *current* user-facing
  documentation referenced it, it was outside the hashed release artifact, and it was
  never executed. The historical `PHASE_2_ACCEPTANCE.md` record does reference it; it
  is retained as written and now carries a superseded-procedure note. Its supply-chain guards are removed with it. GitLab support for
  *consumers* is unaffected: `review.gitlab-ci.yml` and `review-child.gitlab-ci.yml`
  are unchanged and remain covered by the live evidence campaign.

### Fixed

- `test_release_tools.py` no longer assumes the checked-in release artifact is an
  unbound draft. The repo-state guard is scoped by declared status — a draft must carry
  no verification binding, an active release must carry one — and the manifest tests
  derive the release version from the artifact instead of hardcoding it. The first
  assumption broke `make quality` on any release commit; the second broke it on every
  post-release draft reset. Its release-version derivation is also placed after the
  runtime-image skip guard, so importing the module inside an image that has no
  `release/` directory skips cleanly instead of raising `ImportError` — which broke the
  image build once before it was caught.

## [1.0.1] - 2026-07-30

### Known issues

- `make quality` on the 1.0.1 release commit fails
  `test_release_tools.py::test_draft_has_no_historical_verification_binding` and
  `test_populated_synthetic_draft_verification_remains_valid`. Both assert that the
  checked-in release artifact is an unbound draft, which a release commit must
  violate. Pre-existing since #95, not a 1.0.1 regression — the 1.0.0 release commit
  carries the same activated state. No product code, image, or evidence is affected;
  the tests are module-skipped inside the runtime image, whose own suite passes.
  Fix queued for 1.0.2. See [`release/1.0.1.md`](release/1.0.1.md).

### Changed

- Reviewer model IDs in `review.yaml` must fully match the supported model-ID
  grammar. A malformed YAML value, including a trailing newline, is rejected
  with `model_error` before the reviewer CLI is invoked.
- The Cursor permission smoke now requires an explicit exact model argument and
  rejects the discovery placeholder `auto` before invoking Docker.
- Posted review output now uses `render-body.v3`: free-text and path-shaped model
  values render as literal data, malformed suggestions remain visible as data, and
  fragment-aware truncation keeps spans atomic, blocks closed, and trusted
  footers/markers intact. Consensus artifacts remain `consensus.v1`. (These entries
  were previously filed under 1.0.0; `render-body.v3` landed after that tag and has
  never shipped in a release.)
- Prose in posted reviews now wraps instead of scrolling horizontally. Bodies,
  evidence, and critique rationale render as a paragraph of one code span per line
  rather than a `text` fenced block, which reads the same but reflows at the comment
  width on both GitLab and GitHub. Suggestions keep the fenced block, because they
  are code. Every model-authored value still renders inside a `code` or `pre`
  element — the boundary that also keeps model text away from both platforms'
  post-render autolink, mention, and issue-reference filters.

### Migration

- The posted-body format is `render-body.v3`. Existing bot-authored inline threads
  receive a one-time body update on the next review run; issue IDs, state records,
  and marker grammar remain unchanged. Deployments tracking `main` before this
  change see one further refresh, because the prose format changed within v3.

## [1.0.0] - 2026-07-25

### Security

- Prepare now builds `repo_snapshot` with a shared contained copier that never
  follows symlinks and rejects FIFO/socket/device nodes. Traversal requires
  `dir_fd`-relative `O_NOFOLLOW|O_DIRECTORY` opens (no path-based directory
  fallback). Hostile checkout links (including `/proc/self/environ`) cannot
  materialize prepare-job environment data into uploaded input artifacts.
  Repositories that intentionally track symlinks fail closed until a
  non-followed link representation exists. Snapshot directory depth is capped
  at 512; published `repo_snapshot` directories use mode `0755`. Contained prepare
  requires Linux/macOS `dir_fd` primitives (Windows local prepare fails closed).
- `AI_REVIEW_LOCAL_MOCK=1` now also requires `AI_REVIEW_ALLOW_LOCAL_MOCK=true`,
  including when a reviewer CLI or credential is missing. This prevents silent
  accidental fallback; production still relies on `AI_REVIEW_REQUIRE_REAL_*=1`
  because an actor able to inject both mock variables can enable mock mode.

### Changed

- Code Tribunal now declares container images and CI templates as its only
  supported distribution artifacts. Python modules remain internal container
  implementation details loaded from `/opt/ai-review/src`.
- Contributor tools are exactly pinned in `requirements-dev.txt` and covered by
  the repository supply-chain check.
- Schema-backed internal artifact types now match every shipped JSON schema,
  including critique, adapter-status, raw-finding, and state-alias artifacts.
  `make quality` is the canonical local and CI gate for Ruff, pytest with
  coverage, whole-package mypy, supply-chain validation, and compilation;
  installed checker failures can no longer fall through to successful fallback
  commands.
- State retention controls are named for their actual units:
  `keep_resolved_records` and `keep_stale_records` retain bounded counts of
  records rather than run windows.
- Finding batches now record batch-quality fields (`raw_finding_count`,
  `accepted_finding_count`, `dropped_finding_count`, `usable_for_resolution`)
  and bind `effective_config_sha256`. Consensus panel seats and absence-based
  resolution use only reviewers with trustworthy empty-or-valid evidence;
  all-dropped malformed output cannot resolve open findings or manufacture
  panel success. Consensus artifacts expose `resolution_eligible_reviewers`.
  `failed_reviewers` now includes all-dropped-but-`success` adapters (they are
  not operational panel seats), which can weaken blocking and trip alerting that
  keys off failed-seat counts.
- Gate evaluation fails closed on post/state failures before consulting
  `merge_gate.enabled`. Advisory mode disables finding-based blocking only.
  As defense-in-depth for the SPEC-33 one-run binding, `evaluate_gate` now also
  requires the `post_result` to carry the same `run_id` as the consensus and
  fails closed on a missing, empty, or mismatched value. The gate CLI already
  schema-validates a required non-empty `run_id`, so this is a redundant
  in-function guard for direct callers rather than a reachable-bypass fix.
- The deterministic mock reviewer accepts `AI_REVIEW_MOCK_SCENARIO`
  (`default`, `blocking`, `blocking_alt`, `advisory`, `none`) to emit a chosen,
  schema-valid finding set when the mock path runs (`AI_REVIEW_LOCAL_MOCK=1`
  with `AI_REVIEW_ALLOW_LOCAL_MOCK=true`).
  `blocking_alt` shares identity with `blocking` (same title, category, and
  anchor) but a different body, so a lifecycle can exercise the changed-body
  in-place update deterministically. This lets validation and live-evidence
  lifecycle runs drive the real posting/state/gate path token-free and
  reproducibly instead of depending on a weak model to emit a usable finding.
  Ignored by the real reviewer CLIs and by production templates.
- Prepare records `effective_config_sha256` (misconfiguration detector for
  cross-job policy/env drift, not tamper-proofing). The digest covers reviewer
  models/toggles/`max_findings`, consequential panel/severity fields, and
  critique policy including `blind_reviewer_identity`. Consensus fails (exit 3)
  on consequential divergence, wrong run IDs, duplicate/disabled
  reviewer/critic evidence, success-batch model/digest mismatches, critique
  critic≠filename spoofing, unknown critique targets, or malformed consumed
  artifacts (including garbage JSON / schema errors). Digest checks are
  success-only; non-success batches with a mismatched digest degrade the panel
  instead of hard-failing the run. Consensus does not repair critique identity
  fields — missing/blank critics fail schema validation before accept.
  Unreadable/malformed JSON surfaces as `cannot read artifact`; programming
  errors in the reducer are not mapped to integrity exit 3.
- Posting now degrades update-path platform failures to summary fallback with a
  structured `partial_failed` result, and GitLab/GitHub HTTP clients retry
  idempotent GET/PUT/PATCH calls on 429/5xx/connection errors (including
  `requests` proxy/transport subclasses such as `ProxyError`). Exhausted
  connection failures on any verb, including non-retried POST, are normalized
  to platform API errors instead of raw transport exceptions.
- GitLab prepare fetches MR diffs from the paginated `/diffs` endpoint. When
  GitLab collapses an otherwise reviewable file, prepare recovers that exact
  entry through the deprecated `/changes` raw-diff compatibility endpoint and
  still fails loudly if the fallback overflows, is ambiguous, or remains
  incomplete. Prepare revalidates the complete MR diff version after collection
  so paginated and fallback reads cannot silently mix revisions.
- Consensus groups now preserve reviewer suggestions and distinct evidence, and posted
  findings surface critique dispute rationales in a Dissent section.
- Posted findings and advisory summaries preserve complete model-authored content up to
  the GitLab or GitHub comment-size limit, with deterministic size-limit fallbacks.
- Project description now covers GitLab merge requests and GitHub pull requests.
- GitLab web/API pipelines create AI review jobs only when a merge request IID is
  present, and the trust auditor now reserves the shipped Cursor jobs.
- State-load failure policy is now the explicit boolean
  `state.fail_closed_on_load_error`; state writes remain unconditionally fail-closed
  on overflow.
- Active release inputs now require cited evidence records to be exact
  `Status: passed` against the claimed runtime source and image digests (or an
  explicit `Release-evidence-waived` reason also registered under
  `verification.evidence_waivers` in the hashed release-inputs artifact).
  Release inputs are rejected at `status: active` unless that gate passes.
  Historical Identity prose is not a release binding; records must carry
  explicit `Release-*` fields, HTML comments are ignored when parsing evidence
  fields, and accepted waiver IDs/reasons are printed by the validator.
- Cursor is documented as experimental / outside the 1.0 evidence matrix.
  Semantic grouping env overrides are rejected; YAML keys remain disabled and
  outside the 1.0 compatibility guarantee.
- Adapter shell refusals that require `AI_REVIEW_ALLOW_LOCAL_MOCK=true` now
  surface as `config_error` rather than `model_error`.

### Fixed

- GitHub prepare now trusts only the exact resolved checkout for each Git command,
  allowing revision validation to run when a container uid differs from the owner
  of the runner-mounted workspace without changing global Git configuration.

### Removed

- Removed the incomplete Python distribution metadata, `py.typed` marker,
  package version export, and editable-install contributor workflow. The
  repository `pyproject.toml` now contains tool configuration only.
- Removed inert `critique.max_rounds`, deprecated top-level
  `state.overflow_behavior` compatibility, the ignored `access` argument from
  `create_runtime_platform`, and unused platform protocol shadow shapes.
- Removed hand-rolled YAML and JSON Schema fallback parsers; PyYAML and jsonschema
  are hard runtime dependencies and missing imports now fail fast.
- Removed the deprecated `GITLAB_READ_TOKEN` / `GITLAB_WRITE_TOKEN` fallback; only
  `GITLAB_TOKEN` is accepted for GitLab prepare and post.
- Removed the unused `python-gitlab` runtime dependency from the internal runtime set and base image
  (the in-tree requests-based GitLab client is the only integration path).
- Removed the unused `respond` adapter stage, direct OpenRouter reviewer module,
  trigger helper, and the unproduced `skipped_advisory`, `unanchored`, and
  `superseded` contract values.
- Removed the inert `state.retention.overflow_behavior` and
  `state.retention.keep_superseded_runs` configuration keys.

### Migration

- Finding-batch and critique-batch consumers must accept the new required
  quality/digest fields (`usable_for_resolution`, `effective_config_sha256`,
  and finding counts). Older finding batches without those fields are rejected
  at the consensus CLI boundary (exit 3) rather than treated as resolution-eligible.
- **All prior prepare `effective_config_sha256` digests are invalidated** by the
  expanded effective-config summary (`max_findings`,
  `critique_blind_reviewer_identity`, and related panel/severity/critique keys).
  Re-run prepare (do not reuse stale input artifacts) before consensus.
- Ensure `AI_REVIEW_*` overrides are scoped identically across prepare, review,
  critique, consensus, post, and gate jobs (project/group variables or workflow
  env). Job-scoped mismatches that used to warn now fail consensus. Changing
  panel quorum, severity policy, `max_findings`, or critique policy flags also
  changes the effective-config digest and requires a fresh prepare.
- Prepare rejects every symlink in the reviewed checkout when building
  `repo_snapshot`. Repositories that intentionally track symlinks must remove or
  replace them before review, or wait for a future non-followed link
  representation.
- Replace any remaining `GITLAB_READ_TOKEN` / `GITLAB_WRITE_TOKEN` CI variables with a
  single `GITLAB_TOKEN` project access token (`api` scope) used by prepare and post.
- Consensus `category` inputs are now restricted to the finding-batch enum at the
  posting boundary. Pipeline-produced artifacts remain compatible; hand-edited or
  third-party artifacts with arbitrary categories must be corrected before posting.
- Replace legacy top-level `state.overflow_behavior: fail_closed` with
  `state.fail_closed_on_load_error: true`; the legacy key is now rejected.
  Remove `critique.max_rounds`. Rename `state.retention.keep_resolved_runs` and
  `state.retention.keep_stale_runs` to `keep_resolved_records` and
  `keep_stale_records`. Remove `state.retention.overflow_behavior` and
  `state.retention.keep_superseded_runs` from custom configurations; they are now
  rejected as unknown keys.
- Python consumers must switch to the supported digest-pinned containers and CI
  templates. Direct source imports remain available only as an unsupported
  contributor/testing mechanism.
- Ensure `panel.min_successful_reviewers_for_resolution` and
  `panel.quorum.votes_required` do not exceed the enabled reviewer count. When reducing
  the panel to one enabled reviewer, set the blocking, resolution, and voting thresholds
  to `1`.
- Consumers of the JSON schemas or Python types must remove the retired `respond`,
  `skipped_advisory`, `unanchored`, and `superseded` values before upgrading.
- Remove any `AI_REVIEW_PANEL_GROUPING_SEMANTIC_*` environment overrides; semantic
  grouping is experimental YAML-only and those env names are rejected.
- Mock-enabled preflight or evidence jobs must set `AI_REVIEW_ALLOW_LOCAL_MOCK=true`
  alongside `AI_REVIEW_LOCAL_MOCK=1`. Never enable either on production consumer
  projects.
- `verification.evidence_waivers` is now required on
  `code_tribunal.release_inputs.v1` (use `{}` when unused). The same object is
  copied into the external release manifest; keep schema_version at `.v1`.

### Known issues

- **GitHub: pull requests that add or delete files can lose findings and fail the
  review.** GitHub renders an added file's diff with `--- /dev/null`, which anchor
  resolution rejects as an absolute path while scanning for the anchor's file. The
  affected findings are dropped; when every seat is affected, `consensus` exits 3,
  `post`/`gate` are skipped, and the required `gate` check cannot succeed. It
  triggers for a finding on an added or deleted file, or on a file ordered after one
  in the diff, and it affects real reviewers as well as the deterministic mock.
  GitLab is unaffected (its prepared diff uses `--- a/<path>`). No state is
  corrupted. Workaround: split file additions into a separate change request, or
  re-run once the added file has merged. Fix scheduled for 1.0.1. See
  [`release/1.0.0.md`](release/1.0.0.md) for detection details.

## [0.4.0] - 2026-07-14

### Changed

- The shipped configuration now contains only controls consumed by production
  code; inert policy, integration, and metadata placeholders were removed.
- Improvement specs now distinguish completed work, independently archived
  plans, and evidence-backed follow-up gaps.
- GitHub Actions now selects the GitHub posting/state backends at runtime, passes
  provider credentials only to model jobs, requires the real reviewer CLIs, and
  treats missing optional critique artifacts as a warning before consensus.
- Platform adapter construction now lives in a dedicated composition root rather
  than the posting and input-bundle CLI modules.
- The shipped GitHub Actions workflow now enables the merge gate by default.

### Removed

- Removed the no-op spend-control runtime and its associated artifact status.
- Removed the unwired issue-tracker helper and its unused state/post-result
  fields.

### Migration

- Custom review configurations must remove the former top-level `jira`,
  `budget`, `severity_order`, and `categories` keys before upgrading. They were
  reserved or inert rather than functional controls and are now rejected as
  unknown keys. Removed nested placeholders such as reviewer `cli_version`,
  panel/degradation metadata, posting marker/locking controls, declarative
  merge-gate settings, state marker versions, per-reviewer limits, and
  declarative security controls must also be removed. The shipped
  `ai-review/config/review.yaml` demonstrates the supported `review_config.v1`
  surface; unknown keys are rejected at every active mapping level.
- GitHub installations that need the previous advisory-only behavior must set
  `AI_REVIEW_MERGE_GATE_ENABLED=false`. Enforcing the gate in the workflow only
  blocks merges when its check is also required by the repository's branch
  protection rules or rulesets.

## [0.3.1] - 2026-07-13

### Added

- Protected child-pipeline entry point for compact GitLab parent pipelines.
- Platform-neutral review contracts, a GitHub platform adapter, and a safe
  GitHub Actions review workflow.
- Reproducible reviewer-image inputs and supply-chain pin validation.

### Changed

- The GitLab review DAG now uses one `ai_review` stage and identity-preserving grouped reviewer job names.
- Pipeline trust auditing now treats child `trigger:include` as a closed
  two-entry allowlist and requires an operator-supplied trusted project and full
  commit SHA. Child bridges must also disable inherited YAML variables and all
  downstream variable forwarding.
- GitLab artifact declarations no longer reference status files that commands do not create.
- Peer-supported advisory findings are surfaced by default through
  `critique.allow_advisory_escalation`; this does not add quorum votes or block
  merges.

### Fixed

- Package metadata now reports the release version instead of the original
  `0.1.0` baseline.
- Runtime-image preflight skips repository-only specification checks that are
  intentionally absent from the production image.

### Migration

- Reviewer jobs were renamed from `review_<reviewer>` and
  `critique_<reviewer>` to `AI review: [reviewer]` and
  `AI critique: [reviewer]`; update custom `needs`, overrides, dashboards, and
  scripts.
- The trust-audit CLI now requires `--mode`, `--template-project`, and
  `--template-sha`. Child mode requires two exact project includes pinned to one
  full commit SHA.
- Child bridges must set `inherit:variables: false`, define no bridge variables,
  and explicitly disable both YAML-variable and pipeline-variable forwarding.

## [0.3.0] - 2026-07-12

### Added

- Hermetic post-to-gate integration coverage, security seeds, and golden consensus snapshots.
- Optional deterministic semantic consensus grouping with a `panel_convergence` summary metric.
- Typed domain contracts across reducer, posting, gate, anchor, and GitLab client boundaries.

### Changed

- Decomposed consensus posting into typed, testable phases.
- Unified severity ordering and unified-diff parsing.

## [0.2.0] - 2026-07-11

### Added

- Apache-2.0 license and open-source project scaffolding.
- Pull request CI for linting, tests with coverage, and strict mypy slices.
- Trusted-pipeline audit tooling and operational runbook.

### Changed

- AI review `body_hash` includes `RENDER_BODY_VERSION`; posted Markdown is unchanged, but existing bot-authored discussion markers receive a one-time update after upgrade.
- Documentation distinguishes implemented behavior from future product ideas.
- Claude adapter endpoint handling requires the exact OpenRouter Anthropic base URL.
- Posted model-authored finding text is redacted before publication.

## [0.1.0] - 2026-07-10

### Added

- Initial public baseline for the CI-native multi-agent review pipeline.
