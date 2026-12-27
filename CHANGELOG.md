# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and this project follows semantic
versioning. Entries before 3.0.0 are in the
[changelog at v4.0.0](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/CHANGELOG.md).

## [Unreleased]

### Changed

- The Claude reviewer no longer sends Claude Code usage metrics to Anthropic. The
  runner now sets `DISABLE_TELEMETRY=1` for it, which also stops Claude Code from
  fetching feature flags.
- A finding that returns after a review confirmed it was gone now reopens its thread.
  Until now the thread stayed resolved and the summary did not list the finding. This
  includes threads that someone had resolved with the platform's button before the
  finding was confirmed gone. Threads that an earlier release already left resolved this
  way are not reopened; see
  [findings that return](docs/reference/revision-lifecycle.md#findings-that-return).
- If someone reopens an automatically resolved thread with the platform's button and the
  next review still confirms that the finding is gone, the thread is resolved again.
  Reply `/ai-review reopen` to keep it open.
- A surfaced finding whose thread was deleted is now listed in the summary on every run.
  Until now it was hidden, or `post` failed on every run. A finding whose thread could
  not be reopened is listed there too.

### Security

- The review state hidden in the summary comment no longer repeats secrets that the
  visible comment redacts. Finding titles are now redacted before they are stored, and
  diff hunk headers and symbols are no longer stored. The next successful review of a
  change cleans its existing state. Earlier versions of the comment can remain in the
  platform's edit history, so rotate any secret that a review quoted.

## [5.0.0] - 2026-12-24

### Removed

- **Breaking:** the Cursor reviewer, which 4.0.0 paused, is retired. `reviewers.cursor`,
  `AI_REVIEW_CURSOR_MODEL` and `cursor` in `AI_REVIEW_REVIEWERS` are now unknown
  settings and fail prepare. The GitHub reusable workflow no longer declares the
  `CURSOR_API_KEY` secret, and neither template runs a Cursor job. Claude, Codex and
  OpenCode remain. A panel needs at least three seats, so none of them can be
  switched off.
- The images no longer contain Code Tribunal's test fixtures and smoke tests.

### Changed

- A Claude review whose every repository call was refused is now recorded as
  `model_error`. Until now it counted as a success when the refused paths were
  outside the review folder, although the reviewer had seen only the diff.

### Fixed

- Claude is told the exact folder its repository tools may read, so it should no
  longer guess a path outside that folder and give up.

### Upgrade

Before upgrading, remove every Cursor setting:

- GitHub: if your caller lists its secrets by name, delete the `CURSOR_API_KEY` line.
  GitHub rejects a caller that passes a secret the workflow does not declare. Callers
  that use `secrets: inherit` need no change.
- GitLab: delete the `AI_REVIEW_CURSOR_MODEL` variable, because prepare rejects it.
- Both: remove `cursor` from `AI_REVIEW_REVIEWERS`, and `reviewers.cursor` from any
  custom YAML, even where it is disabled.

Then take the base image, reviewer image and canonical template together: GitHub
callers re-pin the reusable workflow to the release commit, and GitLab
deployments copy `ai-review/ci/review.gitlab-ci.yml` from `v5.0.0` unchanged.
Review state needs no migration from 4.x.

After the upgrade, delete the stored `CURSOR_API_KEY`, which nothing uses. The canary
and `make demo-preflight` no longer check how it is protected.

### Known limitations

The [third-party notices](ai-review/images/licenses/THIRD_PARTY_NOTICES.md) are not
complete: several components embedded in Bun have no individual notice, and the
smaller Rust and JavaScript libraries inside the CLIs are not listed. Claude Code
is proprietary and ships unmodified under Anthropic's own terms.

GitLab source snapshots are live-tested only on detached merge request pipelines.
This release's canary is panel, lifecycle and hostile. The other
[carried live-coverage gaps](docs/evidence/RUNBOOK.md#carried-coverage-gaps)
remain, including fork-based platform checks.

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
