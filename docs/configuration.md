# Configuration reference

Most deployments set only the model and effort variables under
[operator controls](#supported-operator-controls). A custom YAML file can change the
other settings below.

Prepare reads the [shipped configuration](../ai-review/config/review.yaml), your YAML and
your environment variables once, rejects unknown keys, and saves the result in the input
manifest. All later stages use that saved copy, so set variables where prepare can read
them and start again at prepare to change them.

If prepare rejects a setting after an upgrade, see
[settings rejected after an upgrade](#settings-rejected-after-an-upgrade).

## YAML keys

A custom file must contain `schema_version: review_config.v4`. The defaults shown are the
shipped ones.

### Reviewers

`<name>` is `claude`, `codex` or `opencode`. Seats and fields you omit keep their shipped
values. Adapters, credentials and provider endpoints are fixed in the image.

| Key | Type, default | Meaning |
|---|---|---|
| `reviewers.<name>.enabled` | boolean, `true` | Must stay `true`; see [choosing the panel](#choosing-the-panel). |
| `reviewers.<name>.model` | string | OpenRouter model ID. A Codex model must be in the catalog of the pinned Codex CLI, or the seat fails with `model_error`. |
| `reviewers.<name>.effort` | `low`, `medium`, `high`, `xhigh` or `max`; `low` | Passed to the provider unchanged. If the model rejects it, the seat fails. `null` sends no effort. |
| `reviewers.<name>.timeout_seconds` | positive integer, `1800` | Limit for one review. CI stops the job after 40 minutes. |
| `reviewers.<name>.critique_timeout_seconds` | positive integer, `900` | Limit for one critique, independent of `timeout_seconds`. CI stops the job after 20 minutes, so keep it at 900 or less. |
| `reviewers.<name>.max_findings` | integer, `50` | Valid findings kept per seat. The summary reports how many were cut, and the run is graded `degraded`. |

Five seconds of each timeout are reserved for cleanup. Timeouts have no environment
variable. The summary marks a review that used at least 80% of its limit.

### Choosing the panel

A panel needs at least three seats and there are three, so all must stay enabled. With
fewer, losing one seat could make an empty review look clean. The only roster that
`AI_REVIEW_REVIEWERS` accepts is therefore the default, `claude,codex,opencode`; leave it
unset. Prepare rejects unknown and duplicate names.

### Shipped defaults

These inexpensive models are for checking that an installation works.

| Seat | Model | Effort |
|---|---|---|
| Claude | `anthropic/claude-haiku-5.5` | `low` |
| Codex | `openai/gpt-6-luna` | `low` |
| OpenCode | `deepseek/deepseek-v4.1-flash-1017` | `low` |

Each release is tested with real reviews at the shipped efforts; see
[effort routes](evidence/RUNBOOK.md#effort-routes-and-the-three-seat-default-smoke).

### Production model/effort recommendations

Last reviewed: 2026-11-15. Choose one profile and set both the
`AI_REVIEW_<REVIEWER>_MODEL` and `AI_REVIEW_<REVIEWER>_EFFORT` variable for every seat.

| Profile | Claude | Codex | OpenCode |
|---|---|---|---|
| **Budget** | `anthropic/claude-haiku-5.5` / `xhigh` | `openai/gpt-6.1-terra` / `high` | `google/gemini-4-hydrogen` / `medium` |
| **Value / Balance** | `anthropic/claude-sonnet-5.5` / `high` | `openai/gpt-6.1-sol` / `high` | `google/gemini-4-hydrogen` / `high` |

For better reviews, raise Claude Sonnet 5.5 to `xhigh` or `max`, or GPT-6.1 Sol to
`xhigh`, and check the timeouts.

These are recommendations, not tested releases: Haiku 5.5 at `xhigh`, GPT-6.1 Terra and
Gemini 4 Hydrogen have no live evidence on the current pins. Before you call one
validated, run a
[route panel](evidence/RUNBOOK.md#effort-routes-and-the-three-seat-default-smoke).

### Panel

| Key | Type, default | Meaning |
|---|---|---|
| `panel.min_successful_reviewers_for_resolution` | integer from 1 to 3, `2` | Seats that must complete a trustworthy review before a finding that is no longer reported is resolved. |

The rule for [surfacing a finding](reference/consensus.md#grouping-and-independent-support)
has no setting.

### Critique

Every seat runs one critique round. It has no settings and cannot be switched off.

### Posting and state

| Key | Type, default | Meaning |
|---|---|---|
| `posting.mode` | `gitlab_discussions` or `github_reviews`; `gitlab_discussions` | Platform for comments and saved state. |
| `state.retention.max_records` | integer, `200` | Most finding records kept. |

New threads attach to one line on the new, old or unchanged side; a longer range is named
in the text. If a thread cannot be created, the finding goes to the summary.

State is always saved in the bot's summary comment. Open records and human decisions are
always kept, but only the newest five automatically resolved records are. If the review
health and the saved state do not fit in one comment, `post` fails before it writes
anything.

### Limits

| Key | Default | Meaning |
|---|---|---|
| `limits.max_diff_bytes` | `250000` | Largest diff accepted. |
| `limits.max_files` | `200` | Most changed files accepted. |
| `limits.max_fyi_findings` | `50` | FYI findings listed in the summary, which says when more exist. Threads have no such limit beyond `max_findings`. |
| `limits.max_prompt_bytes` | `500000` | Largest prompt sent to a model. |

## Platform differences

| Concern | GitLab | GitHub |
|---|---|---|
| Installation | Protected direct include | Small caller of the reusable workflow at a release SHA |
| Threads | Discussions | Review comments |
| Summary and state | Note by the token's bot | Comment by the configured bot login |
| Who can give commands | Developer or higher | Verified write access |
| Resolving threads | Discussion API | GraphQL, optionally with a resolve token |
| Forks | Protected variables are withheld | External forks are always skipped |
| Concurrent runs | Prepare and post share one lock per merge request | Runs of one pull request queue; an outdated run changes nothing |
| Diff | Merge-request diff API, with a checked raw-diff fallback | Raw comparison of fixed base and head commits |
| Snapshot | Isolated checkout of the source commit | Clean checkout of the pull request's head |

Artifact retention is under [artifacts](reference/artifacts-and-schemas.md#retention).

## Environment variables

Prepare rejects any `AI_REVIEW_` name it does not know, including typos and removed
settings.

### Supported operator controls

| Variable | Default | Meaning |
|---|---|---|
| `AI_REVIEW_CLAUDE_MODEL`, `AI_REVIEW_CODEX_MODEL`, `AI_REVIEW_OPENCODE_MODEL` | YAML model | Model ID for the seat. |
| `AI_REVIEW_CLAUDE_EFFORT`, `AI_REVIEW_CODEX_EFFORT`, `AI_REVIEW_OPENCODE_EFFORT` | YAML effort | An effort level, or `unset`; see [below](#effort-inheritance-and-clearing). |
| `AI_REVIEW_REVIEWERS` | unset | Leave unset; see [choosing the panel](#choosing-the-panel). |
| `AI_REVIEW_POSTING_MODE` | YAML | `gitlab_discussions` or `github_reviews`. The GitHub workflow sets it. |
| `AI_REVIEW_MANUAL` | unset | Exactly `true` makes reviews start by hand. |
| `AI_REVIEW_GITHUB_BOT_LOGIN` | `github-actions[bot]` in the GitHub workflow | Expected author of the summary comment that holds the state. |

#### Effort inheritance and clearing

An empty or missing effort variable keeps the YAML effort, also when you change only the
model. The exact value `unset` sends no effort, so the provider's default applies:

```sh
export AI_REVIEW_CODEX_MODEL=openai/your-model
export AI_REVIEW_CODEX_EFFORT=unset
```

`unset` works only in the variable. In YAML, use `effort: null`.

### Credentials

Never print these or put them in artifacts.

| Variable | Used by | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | reviewers | Model calls of all three seats. |
| `GITLAB_TOKEN` | prepare, post | GitLab API access with `api` scope. |
| `GITHUB_TOKEN` | prepare, post | GitHub API access, supplied by Actions. |
| `GH_TOKEN` | prepare, post | Fallback for local or custom workflows without `GITHUB_TOKEN`. |
| `AI_REVIEW_GITHUB_RESOLVE_TOKEN` | post | Fine-grained token with Pull requests read/write and Metadata read. Needed when the built-in token cannot check a commenter's access, as in most organization repositories, or cannot resolve threads. |
| `ANTHROPIC_AUTH_TOKEN` | Claude, internal | Copied from `OPENROUTER_API_KEY`. Do not set it. |

"Used by" does not say which CI jobs can see a secret. The GitHub workflow gives
`OPENROUTER_API_KEY` only to the review and critique jobs. On GitLab, every job in the
pipeline inherits project and group variables, so the clean environment that the runner
builds for each reviewer is the only barrier there.

### Platform and provider runtime

| Variable | Default | Purpose |
|---|---|---|
| `GITHUB_API_URL` | `https://api.github.com` | GitHub API; Actions sets it on GitHub Enterprise Server. |
| `CI_API_V4_URL` | set by GitLab | GitLab API. |
| `GITLAB_API_URL` | none | GitLab API for custom runtimes without `CI_API_V4_URL`. |

Never take these from configuration that a merge request can change.

### Template and internal runtime variables

The templates or the runner set these. Do not override them.

| Variable | Purpose |
|---|---|
| `AI_REVIEW_BASE_IMAGE`, `AI_REVIEW_REVIEWER_IMAGE` | GitLab image pins. |
| `AI_REVIEW_TRUSTED_IMAGE_SHA` | Source commit of both GitLab image pins. |
| `AI_REVIEW_PACKAGED_RUNTIME` | Marks the packaged image; no effect in production. |
| `AI_REVIEW_CONFIG` | Configuration path, read only by prepare. |
| `AI_REVIEW_INPUT_DIR`, `AI_REVIEW_OUTPUT_DIR` | Bundle and output folders of a reviewer. |
| `AI_REVIEW_GITHUB_PR_NUMBER`, `AI_REVIEW_GITHUB_EXPECTED_HEAD_SHA` | Pull request and head commit that prepare must use. |
| `AI_REVIEW_REVIEWER`, `AI_REVIEW_STAGE`, `AI_REVIEW_MODEL`, `AI_REVIEW_EFFORT`, `AI_REVIEW_RENDERED_PROMPT` | Seat, stage, model, effort and prompt file of one reviewer run. |
| `AI_REVIEW_LOCAL_MOCK` | Exactly `1` selects the mock reviewer, together with the next variable. The templates set `0`. |
| `AI_REVIEW_ALLOW_LOCAL_MOCK` | Must be exactly `true` for the mock to run. Never set either in production. This prevents accidents, not attacks: anyone who can set both can enable the mock. |
| `AI_REVIEW_MOCK_SCENARIO` | Findings of the mock: `default`, `blocking`, `blocking_alt`, `advisory` or `none`. |
| `AI_REVIEW_CANARY_PLATFORM`, `AI_REVIEW_CANARY_REVIEWER_IMAGE` | Set only by the Candidate Canary. Reviewers never see them. |
| `ANTHROPIC_BASE_URL`, `OPENROUTER_BASE_URL` | Provider endpoints, always `https://openrouter.ai/api` for Claude and `https://openrouter.ai/api/v1` for Codex. The runner overrides any value you set. OpenCode has the second one built in. |
| `DISABLE_TELEMETRY` | Always `1` for Claude, so that it sends no [usage metrics](https://code.claude.com/docs/en/data-usage) to Anthropic. |
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `OPENCODE_CONFIG_DIR`, `OPENCODE_CONFIG_CONTENT` | OpenCode's temporary folders and generated configuration. |

Without the mock variables, a missing CLI or credential always fails the seat.

Used only to build and test the images: `AI_REVIEW_BASE_TAG`, `AI_REVIEW_REVIEWER_TAG`,
`AI_REVIEW_IMAGE_TAG`, `AI_REVIEW_CLAUDE_NPM_PACKAGE`, `AI_REVIEW_CODEX_NPM_PACKAGE` and
`AI_REVIEW_OPENCODE_NPM_PACKAGE`.

## Stage visibility and integrity

Every later stage checks the configuration in the manifest against its digest,
`effective_config_sha256`, and stops if it is missing, incomplete or changed: consensus
exits 3, `post` exits 1 before it contacts the platform, and a reviewer writes no outcome.
Changing variables after prepare therefore has no effect on that run.

The digest detects mixed or damaged artifacts. It does not protect against someone who
controls a trusted job. See also
[artifact admission](reference/artifacts-and-schemas.md#outcomes-and-admission).

## Settings rejected after an upgrade

Read the **Upgrade** section of every release between your old and new versions in the
[changelog](../CHANGELOG.md).

| Rejected setting | What to follow |
|---|---|
| `reviewers.cursor`, `AI_REVIEW_CURSOR_MODEL`, or `cursor` in `AI_REVIEW_REVIEWERS` | [5.0.0 upgrade](../CHANGELOG.md#500---2026-12-24) |
| A `schema_version` other than `review_config.v4`, or a key removed in 3.0 | [Migrate to 3.0](#migrate-to-30) |
| Anything else | Check the spelling on this page, then the changelog |

## Migrate to 3.0

This is the configuration part of the [3.0 upgrade](operations.md#upgrade-to-30). From
1.x, rebuild the file from the keys on this page.

1. Set `schema_version: review_config.v4`.
2. Remove these keys. Their safe behavior is now fixed.
   - The whole `critique` section: `critique.enabled`, `critique.blind_reviewer_identity`
     and `critique.allow_severity_downgrade`.
   - The whole `security` section.
   - `posting.inline_multiline`, `posting.v1_inline_sides`, `posting.stale_head_guard` and
     `posting.fyi_mode`.
   - `state.checksum_required`, `state.fail_closed_on_load_error`,
     `state.recover_from_discussion_markers`, `state.retention.max_state_bytes` and the
     retention keys per status.
3. Delete `AI_REVIEW_CRITIQUE_ENABLED` and the enable flags per seat from your CI variables
   and rules.
4. Remove `--config` from custom consensus and post commands. Only prepare accepts it.

You can keep reviewer settings, the resolution threshold, limits, the record cap and the
posting mode.
