# Artifacts and schemas

Every stage passes files, not in-memory model decisions, to the next stage.
Artifacts from different runs or effective configurations must never be mixed.

| Path | Producer | Consumer | Schema or contract |
|---|---|---|---|
| `inputs/manifest.json` | prepare | all later stages | revision, run ID, and effective-config binding: the whole validated config as `effective_config` and its digest as `effective_config_sha256`, which later stages consume and validate |
| `inputs/mr.diff` | prepare | prompt rendering, anchoring | complete bounded diff for one verified revision; no standalone schema |
| `inputs/repo_snapshot/` | prepare | reviewers | contained regular files/directories; no symlinks or special files |
| `inputs/prior_decisions.json` | prepare | prompt rendering | compact settled/open history derived from authenticated state; `prior_decisions.v1` inline contract |
| `out/status/<stem>-<kind>-debug.txt` | adapter runner on parse or validation failure, timeout, or a nonzero exit with output | operator | redacted bounded head/tail previews, newline structure preserved; diagnostic text, no schema |
| `out/status/<stem>-<kind>-raw-stdout.txt` | adapter runner on parse or validation failure, timeout, or a nonzero exit with output | operator | complete redacted adapter stdout, bounded at 2,097,152 characters with an explicit truncation marker; diagnostic text, no schema |
| `out/findings/<reviewer>.json` | reviewer adapter | consensus/critique | [`finding_batch.schema.json`](../../ai-review/schemas/finding_batch.schema.json) |
| `out/pooled_findings/<reviewer>.json` | critique preparation | operator | `pooled_findings.v2`, no standalone schema; audit copy of the pool and short-ID mapping held in runner memory |
| `out/critiques/<reviewer>.json` | critic adapter | consensus | [`critique_batch.schema.json`](../../ai-review/schemas/critique_batch.schema.json) |
| `out/consensus/consensus.json` | consensus | post/operator | [`consensus.schema.json`](../../ai-review/schemas/consensus.schema.json); `consensus.v3` contains state-free groups, `surface`/`fyi` decisions and required `run_health` |
| `out/post/post_result.json` | post | operator | [`post_result.schema.json`](../../ai-review/schemas/post_result.schema.json) |
| encoded summary comment | post | later prepare/post | [`state.schema.json`](../../ai-review/schemas/state.schema.json) plus author verification and the embedded `state_hash` |

GitHub and GitLab manifests record `selected_head_sha` and `checkout_head_sha`:
the selected source revision and the actual checkout supplying the snapshot.
They must agree with `head_sha`. GitLab's checkout is temporary and isolated;
its snapshot contains committed LFS pointers and superproject files, not the
runner's hydrated files, submodule contents or synthetic merge tree.

The bundle carries no prompt, rule, or separate YAML configuration copy. Review and critique
render prompts and rules from `prompts/` and `rules/` below the image's trusted
runtime root, never from the bundle or from wherever `AI_REVIEW_CONFIG` points.
Only prepare reads `AI_REVIEW_CONFIG`. Later stages admit the complete resolved
configuration from the manifest and validate `effective_config_sha256`; their
environment cannot reinterpret this run's policy.

`consensus.json` carries `run_health`, an observational record of the run: one
job row per enabled review and critique seat, with
model, effort, stage timeout, outcome, duration, finding counts and the redacted
error, plus a `full`, `degraded` or `rerun_recommended` grade. Consensus builds
it from the admitted finding and critique outcomes. It never changes a group
decision, `panel_status`,
`failed_reviewers`, resolution eligibility, or an exit code. Post renders it as
the first section of the summary comment and refuses an artifact without it.

Every `consensus.v3` group has a signature-derived issue ID. Consensus reads no
state; posting alone matches a group to historical state and chooses a reusable
thread. Producers and consumers must run from one pinned image pair with fresh
artifacts from prepare: artifacts of an earlier schema version are rejected.
Persisted state uses version 2 inside the summary comment, and a v1 ledger must
be converted first; see
[convert a v1 ledger](../operations.md#convert-a-v1-ledger).

`post_result.json` is the terminal artifact: nothing downstream reads it, and
`post` validates it against its schema on write. It is operator diagnostics plus
the job's exit status, not an input to another stage.

Raw model output is normalized through
[`raw_finding_batch.schema.json`](../../ai-review/schemas/raw_finding_batch.schema.json)
or [`raw_critique_batch.schema.json`](../../ai-review/schemas/raw_critique_batch.schema.json)
before it can become a `finding_batch.v2` or `critique_batch.v2`. Reviewers author
`location` (path, side, start/end line and symbol) and finding content. Trusted
finalization resolves the location against the prepared diff and derives the
anchor metadata, hashes and IDs. An unresolvable location drops only that finding.
Every candidate is checked before the per-seat cap; malformed drops and valid
cap omissions remain distinct in the existing quality counts. Neither findings
nor critiques carry numeric confidence.

Critics see anonymized finding content with short IDs such as `F001`, not the
pool's internal source-ID mapping or run/config bookkeeping. Finalization maps
those references through the exact `pooled_findings.v2` pool used to render the
prompt, held in runner memory and bound to the run, critic and effective config.
The audit file is never reloaded after the model runs. An unknown target or
duplicate reference fails the critique batch.
Schema validity alone does not make a reviewer resolution-eligible: consensus
derives eligibility from success status and the payload: a zero-raw empty
review or at least one accepted finding is eligible. Accepted count is
`len(findings)`; cap omissions are raw minus accepted minus dropped.

Each review/critique batch is the complete execution outcome, including
`started_at`, `completed_at`, monotonic `duration_ms` and nullable redacted
`error_class`/`error_message_redacted`. Failure and skipped outcomes contain no
evidence and zero review counts; success has null errors. Every present file
must pass the stage schema, count arithmetic, filename/registry identity and
exact run/config bindings, including failures. Missing outcomes remain missing
and degrade health; malformed present outcomes fail integrity validation. There
are no status JSON mirrors or persisted eligibility flags. If the runner cannot
admit the manifest binding, it emits a bounded diagnostic and no outcome.
`out/status/` contains only redacted parse, timeout and exit text diagnostics,
which are never reloaded as evidence. The diagnostic stem is the reviewer ID for
review and `critique-<reviewer>` for critique; `<kind>` is `parse`, `timeout` or
`exit`.

In the canonical GitLab template, prepare/review/critique artifacts expire after
seven days; consensus/post evidence expires after 30 days. GitHub retention
follows the repository or organization Actions setting because the workflow does
not override it. Persisted review state lives inside the bot-owned summary comment on
GitLab or GitHub, not in expiring CI artifacts.
