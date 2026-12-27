# Reading a Code Tribunal review

Code Tribunal reviewed your pull request or merge request. This page explains what it posted
and how to answer.

## What it means

- **A thread** is a concern that at least two AI reviewers support. Check it, but it can be
  wrong.
- **Nothing here blocks your merge.** Severity, including `BLOCKER`, only describes impact.
  Your repository may have its own rule that threads must be resolved.
- **The summary comment** starts with the review health and lists findings without a thread:
  - **Findings not posted inline** have as much support as a thread. Check them too.
  - **Advisory (FYI) findings** have the support of only one reviewer, or a majority
    of the reviewers who judged them called them low value ("marked noise").

## How to answer

- **You agree:** fix it and push. If the next review no longer finds the problem and enough
  reviewers completed, the thread is resolved for you. If the problem returns, the thread
  reopens.
- **The finding is wrong:** reply `/ai-review refuted` in its thread.
- **It is right, but you accept the risk:** reply `/ai-review wontfix` in its thread.

Put the command on its own line. It takes effect when the next review runs. You need write
access on GitHub or the Developer role on GitLab; otherwise ask a maintainer.

Prefer a command to the platform's resolve button, which Code Tribunal does not remember. If
you used the button and the next review still finds the problem, the thread stays resolved.
Only the button reopens it then, not `/ai-review reopen`.

See [all commands and rules](reference/revision-lifecycle.md#human-dispositions).

## Did the review find nothing?

A summary can be from an earlier review, and a job can be green because a newer commit
replaced its run. The change is clean only if all of this is true:

1. **The review covers the current change.** Use the newest run. If the change was moved to a
   different target branch, use a run started after that; if there is none, start one or ask
   a maintainer. Wait until it has published.

   In that run's `post_result.json`, `status` must be `success` and `head_sha` must be the
   latest source commit.
2. **The review is complete.** The summary's health is `full`.
3. **Nothing is waiting for you.** There are no open review threads and no "Findings not
   posted inline".
4. **No resolved thread hides a finding.** This happens if someone used the resolve button
   while reviews still report the finding. In release 5.0.0 and earlier, it also happens when
   a finding returns after its thread was resolved automatically.

   In the run's `consensus.json`, each finding with `"decision": "surface"` still needs
   attention, unless someone with the required access settled it with `/ai-review wontfix` or
   `/ai-review refuted`. Find its thread by title and file.

| File | GitHub artifact | GitLab job |
|---|---|---|
| `post_result.json` | `ai-review-post` | `post_ai_review` |
| `consensus.json` | `ai-review-consensus` | `consensus_ai_review` |

If you cannot open a file, or cannot tell which target branch the run compared with, ask a
maintainer. They can check `inputs/manifest.json` of the same run.

## Example

This thread is from a [public demo pull request](https://github.com/seanleecoder/code-tribunal-demo/pull/77),
shortened:

```markdown
**AI review: MAJOR security**

Title: `Reusable workflow re-pinned to a new commit with secrets inherited`

Body:
`... Before merging, confirm that e12b02a5 is the intended v5.0.0 release upstream ...`

Support:
- Direct reviewers: `claude`
- Agreeing critics: `codex, opencode`
- Independent support: 3
- Status: surfaced for discussion
- Merge decision: left to maintainers and downstream automation
```

The health line in its summary comment starts with:

```markdown
**Review health: full.** 3 of 3 review seats and 3 of 3 critics completed.
```
