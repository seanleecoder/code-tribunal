# Finding lifecycle across revisions

Each surfaced finding has a saved record: its issue ID, position, status and thread.
`post` matches the findings of every new review to these records.

## Normal progression

1. A new finding gets a record and a thread.
2. A finding matches its record by issue ID, source finding or context hash. It keeps its
   thread even if the line moved, and an explanation that changed updates the thread.
3. A finding that is no longer reported is resolved if enough eligible reviewers
   completed. Otherwise it becomes `stale_unverified` and its thread stays open.
4. A resolved finding that surfaces again [reopens its thread](#findings-that-return).
5. If a match is ambiguous or its record is already taken, the finding goes to the summary
   and no thread changes. The candidate records are not resolved as absent, settled ones
   stay settled, and commands on them still apply.

Rerunning the same review updates or skips the same thread instead of posting a new one.
This needs intact saved state. Tests:
[`test_publish_e2e.py`](../../ai-review/tests/integration/test_publish_e2e.py),
[`test_revision_lifecycle_e2e.py`](../../ai-review/tests/integration/test_revision_lifecycle_e2e.py)
and [`test_post.py`](../../ai-review/tests/unit/test_post.py).

## Human dispositions

Reply in the finding's thread with a command on its own line. You need Developer access or
higher on GitLab, or Write, Maintain or Admin on GitHub. The command takes effect when the
next review reaches `post`; a comment starts no run.

| Command | Effect |
|---|---|
| `/ai-review resolve` | Resolves the thread |
| `/ai-review wontfix` | Accepts the risk: resolves the thread and keeps matching findings out of threads in later revisions |
| `/ai-review refuted` | Rejects the finding as wrong; same effect as `wontfix` |
| `/ai-review reopen` | Reopens the record, and its thread if the record was not already open |

Commands ignore case. The last command in a comment counts, then the latest authorized
comment. A later command replaces an earlier one. If your access cannot be verified,
nothing changes. If the platform fails to resolve the thread, the old status is kept and a
rerun tries again.

Resolving a thread only with the platform's button changes no record. While reviews still
report the finding, `post` leaves that thread resolved.

## Findings that return

If a finding was resolved as absent and a later review surfaces it, `post` reopens the same
thread, even if someone had also resolved it with the button. Threads settled with
`wontfix`, `refuted` or `resolve` stay resolved. A finding that returns only as FYI stays in
the summary, and its thread reopens if it surfaces later. If its record was
[no longer kept](#retention-and-migrations), it gets a new thread.

If reopening fails, `post` reports `partial_failed` and lists the finding in the summary.
The next run tries again while the record is kept.

If the thread of an automatically resolved finding is open again, `post` treats the record
as open. This repairs a run that could not save its state. It also means that if you reopen
such a thread with the button and the next review still does not find the problem, the
thread is resolved again. Reply `/ai-review reopen` to keep it open.

Release 5.0.0 and earlier left the thread of a returning finding resolved. Later releases
cannot tell such a thread from one resolved with the button, so it stays resolved until the
finding is confirmed absent and returns again.

## Missing threads

If the platform's list lacks a finding's saved thread, for example because its first comment
was deleted or the list was incomplete, `post` does not update, reopen or recreate it. Every
run lists the surfaced finding in the summary and adds a warning to `post_result.json`. If
the thread is listed again, `post` uses it again.

Once the finding is confirmed absent, `post` still tries to resolve the thread by its saved
ID. If that fails, it warns, keeps the record open and tries again on the next such run. For
a deleted thread the warning repeats, but the job does not fail.

## Retention and migrations

Open records and human decisions are always kept. Automatically resolved records and total
size are [limited](../configuration.md#posting-and-state); exceeding the limit fails `post`.

When a release renders findings differently, the next run refreshes the text of each
surfaced thread once, and a rollback refreshes it back. IDs, records and resolution do not
change, and settled threads are not refreshed.

Two rollbacks need extra steps: across the
[state v2 change in 3.0](../operations.md#upgrade-to-30), which needs the saved v1 state and
paused reviews, and [after `refuted` was used](../operations.md#rollback-after-refuted-has-been-used).
