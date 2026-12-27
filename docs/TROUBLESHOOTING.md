# Troubleshooting

Find the symptom, check the evidence, then act. "Rerun" means a new run from prepare, unless
the table says otherwise. Do not paste credentials or sensitive model output into issues.

## The review looks wrong or incomplete

| Symptom | Check | Do |
|---|---|---|
| The summary says `degraded` or `re-run recommended` | Its problem list and run details; the consensus log | Follow the summary's advice; never rerun single jobs. See [review health](operations.md#reading-the-review-health) |
| A reviewer job failed | `out/findings/<reviewer>.json` or `out/critiques/<reviewer>.json`, and the job log | Look up the [status](#reviewer-status-meanings), then fix the credential, model or configuration, or rerun if the cause was temporary |
| A reviewer succeeded but does not count | Its raw and dropped counts: every finding was rejected | Use a stronger or compatible model. Do not lower thresholds |
| A reviewer is slow or stuck | `duration_ms`, timeout status, and the timeout files in `out/status/` | Compare with [that stage's own timeout](configuration.md#reviewers) before you raise it |
| `model_error`: `model id has unsupported characters` | `AI_REVIEW_<REVIEWER>_MODEL` | Use a plain provider/model ID, optionally with an OpenRouter `:variant` |
| Consensus exits 3 | The consensus log. It shows either the health of a failed panel or an integrity error | Fix the seats, or rerun if artifacts were mixed or damaged |
| Green run, no comments | `post_result.json` says `stale_head`: a newer commit replaced this run | Let the newer run publish |
| Green run and a summary, but no threads | The health, the FYI list and "Findings not posted inline" | See [did the review find nothing?](reading-a-review.md#did-the-review-find-nothing) |
| An expected finding is only FYI | `support_count`, `contributing_reviewers`, `agreeing_critics` and noise votes in `consensus.json` | Look for lost seats or noise votes; [severity does not matter](reference/consensus.md#grouping-and-independent-support) |

## Posting, threads and commands

| Symptom | Check | Do |
|---|---|---|
| `post` fails | `status` and `warnings` in `out/post/post_result.json`. Findings never cause this | Repair API access or state size, then rerun `post` on the same commit |
| `post` refuses a consensus artifact without `run_health` | Consensus and post ran from different releases | Rerun with both images from one release |
| Resolving or reopening a thread fails | The warnings and platform error: the token may not change the thread, or its first comment was deleted during the run | Repair access and rerun. On GitHub, add a fine-grained resolve token |
| Every run lists a finding and warns that its thread was not found | The warnings, and the `post` log for a pagination limit | Fix the finding or assess it from the summary; the thread is [not recreated](reference/revision-lifecycle.md#missing-threads) |
| `/ai-review` command ignored | The warning that names the comment and author | Reply in the finding's thread with [one command on its own line](reference/revision-lifecycle.md#human-dispositions). In GitHub organizations, configure the resolve token |
| A finding seems to be posted twice | Marker, `issue_id`, record status and the author of the state comment | Restore the state or bot identity if either was lost. A different category or an uncertain match also gives a new thread |

## Prepare and setup

| Symptom | Check | Do |
|---|---|---|
| GitHub: stale input | The change moved on, or the checkout has modified or untracked files | Rerun on the current commit. Never weaken the SHA checks |
| GitHub: dubious repository ownership | Image version, working directory, owner of the checkout and container user | Take all image pins from one release and check custom workflow paths. Never set `safe.directory=*` |
| GitHub: HTTP 406 or diff too large | The prepare log | Split the pull request. The `/files` API is incomplete and no substitute |
| GitLab: truncated or collapsed diff | The path named in the prepare log; both diff APIs failed | Split the merge request or repair GitLab's diffs. Do not skip the file |
| GitLab: version changed while collecting the diff | The current revision | Start a new pipeline; do not reuse artifacts |
| GitLab: trust audit fails | The audit errors: the include's project, commit or path changed, or a reserved job was redefined | Restore the [example include](getting-started/examples/gitlab-direct.yml) exactly |
| The snapshot rejects the repository | The path in `BundleError`: a symlink, a special file or a very deep folder | Remove or replace it. Do not enable following links |
| A setting has no effect | `effective_config` in the manifest | Make the variable visible to prepare and rerun. If the image is too old for it, update all pins together |

## Reviewer status meanings

| Status | Meaning |
|---|---|
| `model_error` | The provider or CLI failed, the credential is missing, the model was rejected, or the output limit was exceeded. A CLI that exits nonzero always gets this (`AdapterExit`), even if it printed a valid review |
| `schema_error` | The output did not have the required structure |
| `timeout` | The stage's timeout was exceeded |
| `config_error` | A setting or variable failed validation |
| `internal_error` | The runner itself failed |
| `unusable` | The review succeeded, but every finding was rejected. Shown only in the health |
| `skipped` | The seat was disabled. Cannot happen while a panel needs all three seats |
| `missing` | No result arrived, usually because CI cancelled the job. Shown only in the health |

For `AdapterExit`, the message names Claude's own error. For Codex it is a fixed text; read
the `exit` files described below.

A `schema_error` that says the model gave no answer, such as `model emitted no answer part`,
points to the model or prompt, not to damaged output.

Do not raise the critique timeout because reviews are slow. Wait for an actual critique
timeout.

## Adapter diagnostics

After a failed parse, a timeout or a nonzero exit, the runner writes two redacted files.
`<stem>` is the reviewer, or `critique-<reviewer>`. After a timeout or nonzero exit, the names
contain `timeout` or `exit` instead of `parse`.

- `out/status/<stem>-parse-debug.txt`: the start and end of the output. Read it first.
- `out/status/<stem>-parse-raw-stdout.txt`: the whole output, up to 2,097,152 characters. Its
  lines are intact, so you can replay it or use it as a test fixture.

A CLI that writes more than 32 MiB to one stream is stopped with `model_error` and
`AdapterOutputLimitError`. Then only the job log has a redacted end of the output. Job logs
show at most the last 4,000 characters of stderr.

## Configuration drift

A run keeps the configuration that prepare recorded, and a stage that finds a different one
stops. To change a setting, set it where prepare can read it and rerun; see
[stage integrity](configuration.md#stage-visibility-and-integrity).

## Local reproduction

```bash
make review-local REVIEWER=claude LOCAL_OUT=/tmp/code-tribunal-review
make consensus-local LOCAL_OUT=/tmp/code-tribunal-consensus
make validate-local LOCAL_OUT=/tmp/code-tribunal-validation
```

These use mock output. A real reviewer sends the repository to its provider, so follow your
data policy. Provider endpoint variables in your shell are ignored; you need not unset them.
