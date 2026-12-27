# Operations

## Failure behavior

| What happens | Result | What to do |
|---|---|---|
| One reviewer or critic fails | The panel is degraded; the other evidence still counts | Read the summary's problem list, then [troubleshoot](TROUBLESHOOTING.md) the seat |
| All findings of a seat are malformed | The seat does not count | Use a compatible model. Do not lower thresholds to hide it |
| No reviewer succeeds | Consensus exits 3 and nothing is posted | Restore the provider or credential, then rerun from prepare |
| Artifacts from different runs or configurations | The first stage that sees it stops | Rerun from prepare |
| GitLab source commit missing, outdated, or changed during prepare | Prepare fails | Start a pipeline on the current source branch; see [source snapshots](getting-started/gitlab.md#source-revision-and-snapshot) |
| Saved state is unreadable, damaged, duplicated or still v1 | Prepare or post stops before publishing | Restore the state or API access; [convert](#convert-a-v1-ledger) a v1 ledger |
| `post` reports `failed`, `partial_failed` or `state_overflow` | The job fails | Fix API access or state size, then rerun `post` |
| A newer commit arrives before posting | `post` changes nothing, reports `stale_head` and exits 0 | Let the newer run publish |
| A finding is a `blocker` | A thread is posted and `post` exits 0 | Treat it as review input |
| The change comes from an external fork | GitHub skips it; GitLab withholds the credentials | Use a trusted review that maintainers control; never expose secrets to fork code |

Losing a reviewer only degrades a run. Losing artifact integrity or saved state stops it.
Findings never fail a job, whatever their severity.

A thread that could not be resolved or reopened also gives `partial_failed`. The old status
is kept, so a rerun tries again once platform access is repaired. A thread
[missing from the platform's list](reference/revision-lifecycle.md#missing-threads) is only
a warning.

Tests: [`test_post.py`](../ai-review/tests/unit/test_post.py),
[`test_consensus_integrity.py`](../ai-review/tests/unit/test_consensus_integrity.py) and
[`test_publish_e2e.py`](../ai-review/tests/integration/test_publish_e2e.py).

## Concurrency

GitLab runs prepare and post of one merge request one at a time. GitHub queues the runs of
one pull request, and an outdated run changes nothing. If you call the Python modules
yourself, you must provide the same locking.

**After a failed or partial `post`,** fix the cause and rerun `post` on the same commit with
the manifest and consensus of that run. You can also rerun everything from prepare, and must
if the artifacts have expired. Never mix artifacts from two runs. If the very first post
failed before it saved its state and a new commit followed, use
[missing ledger repair](#missing-ledger-repair).

**After a degraded review,** rerun from prepare, never single jobs.

## Observability and artifacts

### Reading the review health

The summary comment starts with the review health:

| Health | Meaning | Rerun? |
|---|---|---|
| full | Every review and critique job succeeded, and no finding was dropped or cut | No |
| degraded | A job failed, or findings were dropped or cut, but two supporters were still possible | Optional |
| re-run recommended | The panel failed, two supporters were not possible, or no critic succeeded | Yes, from prepare |
| configuration error | A seat has an invalid setting, such as a model ID | Only after fixing it |

Below it are the jobs that failed. The collapsed run details list every job's model, effort,
outcome, duration and finding counts; `⚠ near limit` marks a job that used at least 80% of
its timeout. A failed panel is not published: the consensus job fails, and its log shows the
same report.

To investigate, read the health, then the failed seat's outcome file, job log and
`out/status/` files, then the consensus and post artifacts. Record the run ID, source commit,
image digests, configuration digest, panel status, failed and eligible reviewers, post status
and warnings before the artifacts [expire](reference/artifacts-and-schemas.md#retention).
Never keep credentials, CLI session files, sensitive prompts, more source code than policy
allows, or model text you do not need.

## Cost controls

Cost depends on the models, effort, timeouts, finding caps and
[size limits](configuration.md#limits). Every run makes three reviews and three critiques.
Code Tribunal does not measure cost; your OpenRouter bill does.

To rehearse posting and state without model calls, set `AI_REVIEW_LOCAL_MOCK=1` and
`AI_REVIEW_ALLOW_LOCAL_MOCK=true` on both the review and critique jobs, and pick a result
with `AI_REVIEW_MOCK_SCENARIO`. Never do this in a production project; see the
[variable reference](configuration.md#template-and-internal-runtime-variables).

## Rollback and cleanup

Restore the previous workflow or template commit together with its own images, and start
again at prepare. Never combine images or a source commit from different releases, or reuse
artifacts of the failed version. Keep the previous state until the rollback is verified. Some
rollbacks need [more steps](#upgrades-and-rollbacks).

If a new credential changes the bot's identity on GitLab, the old state is no longer trusted
and findings may be posted once more.

The installation guides cover uninstalling.

## Incident response

1. Stop all review triggers, or disable the workflow or include.
2. Revoke the provider and platform credentials that may be affected.
3. Save job IDs, source and image digests, artifacts and logs, without secrets or sensitive
   model content.
4. Find out where the exposure happened: trusted jobs, reviewer processes, comments and state,
   artifacts, or network traffic.
5. Rotate credentials and the bot identity, and note what that does to the saved state.
6. Patch, rebuild from a reviewed commit, and rerun the hostile and functional checks. Only
   then turn the triggers back on.
7. Report product vulnerabilities through [SECURITY.md](../SECURITY.md).

## Upgrades and rollbacks

Before an upgrade, read the **Upgrade** section of every release between your version and the
target in the [changelog](../CHANGELOG.md). The cases below need more than that.

### Upgrade to 3.0

From 2.x or earlier, first follow the
[3.0 upgrade](https://github.com/seanleecoder/code-tribunal/blob/v3.1.1/docs/operations.md#upgrade-to-30)
in the 3.1.1 documentation, including its state migration and rollback. Then move to the
current release. Later releases do not contain that procedure or the v1 state converter.

### Convert a v1 ledger

On 3.0 or later, a change last reviewed before the 3.0 upgrade can still hold a v1 ledger.
Prepare and post then stop with `state is v1`. This includes the 2.1.x layout, with a summary
and a separate state note. Convert only that change:

1. Take a [state export](#state-ledger) of the change, which starts by pausing its reviews.
2. Follow the
   [state v2 migration](https://github.com/seanleecoder/code-tribunal/blob/v3.1.1/docs/operations.md#state-v2-migration)
   for one change in the 3.1.1 documentation, and run `scripts/migrate_state_v2.py` from a
   `v3.1.1` checkout. The script sends no requests: apply its update and read it back as
   described there.
3. Rerun from prepare on your existing deployment.

Do not run the full 3.0 upgrade or its rollback for this. They replace your workflow and image
pins, and restoring a v1 ledger leaves state that 3.0 and later reject. If you give up on the
conversion, restore the exported comments; the change stays blocked, as before.

### State ledger

The saved state (the ledger) is inside the bot's summary comment, one per change. Never delete
it to start empty.

**To export it** before a repair or rollback:

1. Pause all review triggers and wait for running prepare and post jobs to finish.
2. As the bot, export **all pages** of top-level comments with their author and note IDs. On
   GitHub:
   `gh api --paginate --slurp repos/OWNER/REPO/issues/NUMBER/comments > notes.json`.
   On GitLab, export every page of `projects/PROJECT/merge_requests/IID/notes` into one JSON
   array.
3. Keep the export until the repair or rollback is verified.

**If `post` created threads but could not save the ledger,** rerunning it on the same commit
finds the bot's threads again. With an existing ledger, it recovers only threads that current
findings or authorized commands need. Without one, it recovers every open thread of that
commit and saves them before it resolves any. It never overwrites existing records or human
decisions, and never treats damaged state as missing.

### Missing ledger repair

If the first summary could not be saved, threads can exist without a ledger. In 2.1.x, a
summary can also exist without its state note. After another push, prepare stops before any
reviewer runs, with an error that names `missing-ledger-repair`. `post` makes the same check.

1. Pause review triggers and wait for active jobs to finish. Export all bot comments, inline
   threads, replies and human commands, on every page. A [state export](#state-ledger) alone
   does not include GitHub's inline threads. Keep the exports until the repair is verified.
2. **If a ledger existed before,** restore it from the latest good export and skip step 3. Do
   not replace human decisions with empty state. [Convert](#convert-a-v1-ledger) a v1 ledger
   before you restore it.
3. **If no ledger was ever saved,** write down the human decisions and command replies. Then
   delete only the bot's orphaned inline root comments, and its summary if it has no ledger.
   Leave all other comments. Findings get new IDs and threads on the next run.
4. Rerun from prepare on the current commit. Check that one summary with a ledger is written.
   Repeat the commands you wrote down in the new threads, and check that they are saved.

Code Tribunal never deletes these threads or starts over by itself.

### Rollback after `refuted` has been used

Images from before `refuted` existed reject a ledger that contains it, and may replay an older
command instead. If nobody ever used `/ai-review refuted`, roll back normally. Otherwise, do
this while the new images still run:

1. Pause automatic triggers and wait for running jobs.
2. [Export](#state-ledger) every affected summary and ledger.
3. Reply `/ai-review wontfix` to every refuted finding, including absent ones and threads with
   earlier `resolve`, `reopen` or `wontfix` commands. It must be the latest authorized command.
   Run reviews until no ledger contains `refuted`, as a status or as a human decision.
4. Read each ledger back and check that the exact old image accepts it. Rehearse on separate
   test changes on both platforms: records must stay `wontfix`, threads resolved and IDs
   unchanged. An unconverted ledger must be refused without any writes.
5. Restore the old image pins and the workflow or template together, then resume.

The live ledger no longer shows which findings were refuted; the export and threads do. A
thread you cannot access blocks the rollback until it is repaired, or restored from a
backup and reconciled. Never delete the ledger to make an old image run.
