# Finding lifecycle across revisions

A surfaced concern is persisted as a finding record with an `issue_id`, anchor
context, rendered body hash, disposition, and platform discussion identity.
Later runs reconcile new consensus against those records.

## Normal progression

1. A new consensus group creates a new record and discussion.
2. An unrelated edit may move the line; a group that still matches its record
   by issue ID, source finding, or context hash keeps the record and its
   discussion and adopts the group's current anchor.
3. A changed explanation updates the existing discussion when identity still
   matches.
4. Sufficient trustworthy reviewers can confirm absence and resolve the record.
5. A resolved finding that surfaces again reopens its thread.
6. An ambiguous match goes to the summary rather than being guessed, and an
   absence too few trustworthy reviewers confirm becomes stale.

Reruns against the same state and consensus are designed to update or skip the
same platform object rather than create a duplicate. This behavior is covered
by the GitHub and GitLab rerun cases in
[`test_publish_e2e.py`](../../ai-review/tests/integration/test_publish_e2e.py),
the cross-revision remap case in
[`test_revision_lifecycle_e2e.py`](../../ai-review/tests/integration/test_revision_lifecycle_e2e.py),
and the unchanged/update/remap cases in
[`test_post.py`](../../ai-review/tests/unit/test_post.py). It still depends on
the state record being authentic and available.

## Human dispositions

Reply on the finding's GitLab discussion or GitHub root inline review comment
with a command on its own line. GitLab requires Developer access or higher;
GitHub accepts Write, Maintain, or Admin.

A command takes effect when the next review run reaches its `post` stage; posting a
comment starts no run.

- `/ai-review resolve`
- `/ai-review wontfix` — settle a concern without fixing it (accepted risk).
- `/ai-review refuted` — settle a finding whose validity a maintainer rejects.
- `/ai-review reopen`

Both `wontfix` and `refuted` resolve the discussion, suppress inline publication
of matching findings, and persist across revisions and absence. `reopen` restores
an open record; `resolve` or `wontfix` can replace `refuted`. Existing `wontfix`
records retain their original disposition. Commands are case-insensitive; the
last command within a note and then the latest authorized note win. Access that
cannot be verified leaves the disposition unchanged. A failed platform resolution
preserves the previous disposition for retry.

Resolving a thread only through the platform UI does not create the durable
`wontfix` disposition or change the stored record. While reviews still report the
finding, `post` leaves that thread resolved. The `reopen` command reopens a thread only
if the stored record is not already open.

## Findings that return

Once enough reviewers confirm that a finding is absent, its record is resolved. If a
later review surfaces the finding again, `post` reopens the same thread. This includes a
thread that someone had already resolved through the platform UI, because the absence was
confirmed before the finding returned. A finding that returns only as an FYI entry stays
in the summary; its thread reopens if the finding surfaces later. `wontfix`, `refuted`
and `resolve` commands still apply, so those threads stay resolved.

A finding whose resolved record was [no longer retained](#retention-and-migrations) gets
a new thread. If reopening fails, `post` reports `partial_failed` and lists the finding in
the summary. The next run tries again while the record is retained.

`post` also compares automatically resolved records with the threads it lists. If such a
thread is open again, its record counts as open. This repairs a run that reopened the
thread but could not save the ledger. It also applies when a person reopens the thread
through the platform UI: if the next review still confirms the absence, `post` resolves
the thread again. Reply `/ai-review reopen` to keep it open.

Release 5.0.0 and earlier do not reopen these threads. They stored the returned finding
as open and left its thread resolved, which looks the same as a thread resolved through
the platform UI. Later releases therefore leave a thread hidden that way resolved until
the finding is confirmed absent and returns again.

## Missing threads

If a finding's saved thread is not in the platform's list, `post` does not update, reopen
or recreate it. A surfaced finding is listed in the summary on every run instead, and
`post_result.json` has a warning that names the thread. Deleting the thread's first
comment has this effect. A very long list can also be incomplete, so `post` keeps the
saved identity and uses the thread again if a later run lists it.

When such a finding is confirmed absent, `post` still asks the platform to resolve the
thread by its saved ID. If that fails, `post` warns and the record stays open, so the next
run that confirms the absence tries again. For a deleted thread, this warning repeats but
does not fail the job.

## Retention and migrations

Active records and human dispositions are always retained; automatically
resolved records and total state size are bounded as described under
[posting and state](../configuration.md#posting-and-state). Overflow is an
operational failure that makes the `post` job exit nonzero. Inline threads
carry a hash of their rendered text alone. The summary comment's hash also
covers the state saved in it. When a release
renders an unchanged finding differently, each surfaced bot-authored inline
thread receives one content refresh on its next run; issue IDs, state records,
and resolution status remain unchanged. A rollback causes one reverse refresh
of surfaced threads; `wontfix`, `refuted` and resolved threads are not re-rendered.
Rolling back across the state v2 cutover requires restoring the saved v1 state with the
old images while reviews are paused; see the
[3.0 upgrade](../operations.md#upgrade-to-30).

Rollback after using `refuted` requires the
[disposition rollback procedure](../operations.md#rollback-after-refuted-has-been-used).
