# Artifacts and schemas

Stages pass files to each other. Never mix artifacts from different runs,
configurations or image versions: artifacts of an earlier schema version are rejected.

| Path | Written by | Read by | Schema or contract |
|---|---|---|---|
| `inputs/manifest.json` | prepare | all later stages | Revision, run ID, and the resolved configuration as `effective_config` with its digest `effective_config_sha256` |
| `inputs/mr.diff` | prepare | prompts, anchoring | Complete diff of one verified revision |
| `inputs/repo_snapshot/` | prepare | reviewers | Regular files and directories only |
| `inputs/prior_decisions.json` | prepare | prompts | `prior_decisions.v1`: settled and open findings from the saved state |
| `out/findings/<reviewer>.json` | reviewer | critique, consensus | [`finding_batch.schema.json`](../../ai-review/schemas/finding_batch.schema.json) |
| `out/pooled_findings/<reviewer>.json` | critique | operator | `pooled_findings.v2`: a copy of the critic's pool and its ID mapping |
| `out/critiques/<reviewer>.json` | critic | consensus | [`critique_batch.schema.json`](../../ai-review/schemas/critique_batch.schema.json) |
| `out/consensus/consensus.json` | consensus | post, operator | [`consensus.schema.json`](../../ai-review/schemas/consensus.schema.json) (`consensus.v3`) |
| `out/post/post_result.json` | post | operator | [`post_result.schema.json`](../../ai-review/schemas/post_result.schema.json) |
| `out/status/<stem>-<kind>-debug.txt` | adapter runner | operator | Redacted start and end of stdout and stderr |
| `out/status/<stem>-<kind>-raw-stdout.txt` | adapter runner | operator | Redacted stdout, cut at 2,097,152 characters |
| Summary comment | post | later prepare and post | [`state.schema.json`](../../ai-review/schemas/state.schema.json), plus author and `state_hash` checks |

The `out/status/` files appear only after a parse or validation failure (`<kind>` is
`parse`), a timeout (`timeout`), or a nonzero exit with output (`exit`). `<stem>` is the
reviewer ID, or `critique-<reviewer>`. No stage reads them back.

## Revision and configuration

`selected_head_sha`, `checkout_head_sha` and `head_sha` in the manifest must agree.
On GitLab the snapshot comes from a temporary, isolated checkout. It holds committed LFS
pointers, not LFS content, and no submodule contents or merge result.

Only prepare reads `AI_REVIEW_CONFIG` and environment overrides. Later stages take the
configuration from the manifest and check its digest. Prompts and rules come from the
image, never from the bundle.

## Outcomes and admission

Each finding or critique batch is the full record of one job: times, `duration_ms`,
status, evidence, and a redacted `error_class` and `error_message_redacted`. A failed or
skipped job has no evidence.

Critique preparation and consensus check every delivered file, including failures:
schema, count arithmetic, file name against the reviewer registry, and exact run and
configuration binding. An invalid file, or a result other than `skipped` from a disabled
seat, fails the run. A missing file only degrades its health. If the runner cannot
validate the manifest, it prints a short diagnostic and writes no outcome.

A review seat is eligible to resolve absent findings if it succeeded and either reported
nothing or had at least one finding accepted. Omissions by the per-seat cap are raw minus
accepted minus dropped findings.

## Model output

Model output is checked against
[`raw_finding_batch.schema.json`](../../ai-review/schemas/raw_finding_batch.schema.json) or
[`raw_critique_batch.schema.json`](../../ai-review/schemas/raw_critique_batch.schema.json)
before it becomes a `finding_batch.v2` or `critique_batch.v2`.

- Reviewers write the finding and its `location`: path, side, lines and symbol. Trusted
  code derives the anchor, hashes and IDs from the diff. A location that does not resolve
  drops only that finding. Every finding is checked before the cap applies.
- Critics see anonymized findings with short IDs such as `F001`. An unknown or repeated
  ID fails the critique batch. The runner keeps the ID mapping in memory and never
  reloads the copy on disk.
- Neither carries a numeric confidence.

## Run health

`run_health` in `consensus.json` has one row per enabled review and critique seat (model,
effort, timeout, outcome, duration, finding counts and redacted error) and a grade:
`full`, `degraded` or `rerun_recommended`. It is informational and never changes a
decision, eligibility or an exit code. `post` shows it first in the summary and refuses an
artifact without it.

## Saved state

State version 2 lives in the bot's summary comment, not in CI artifacts. Convert a
[v1 ledger](../operations.md#convert-a-v1-ledger) first.

## Retention

| Artifacts | GitLab template | GitHub |
|---|---|---|
| Prepare, review, critique | 7 days | Repository or organization setting |
| Consensus, post | 30 days | Repository or organization setting |
