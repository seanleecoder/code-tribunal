# Reading a Code Tribunal review

Code Tribunal reviewed your pull request or merge request. This page explains what
it posted and how to answer.

## What it means

- **A thread** is a concern that at least two AI reviewers support independently. It
  is worth checking, but it can be wrong. If most of the reviewers who completed
  critique successfully and did not report the finding mark it as low value, it
  goes to FYI.
- **Nothing here blocks your merge.** Severity, including `BLOCKER`, describes impact
  only. Your repository may have its own rule that threads must be resolved.
- **The summary comment** starts with the review health and lists findings that
  were not posted as threads:
  - **Findings not posted inline** have as much support as a thread. Check them too.
  - **Advisory (FYI) findings** have support from only one reviewer or received a
    majority of low-value votes. The summary says "marked noise" when a finding
    would have qualified for a thread without those votes.

## Did the review find nothing?

A summary can still show an earlier review. A green job can also mean the review
skipped publication because a newer commit superseded it. Check in this order:

1. **The review covers the current change.** Use the newest review run for your pull
   request or merge request. If it was retargeted, use a run started after the most
   recent retarget. Changing the target branch can change the diff while leaving
   the source commit unchanged. If no review has started for the new target, start
   one or ask a maintainer. Wait for that review to publish before using the summary.

   Open `post_result.json` from that run. On GitHub it is in the `ai-review-post`
   artifact. On GitLab it is in the artifacts of the `post_ai_review` job. `status`
   must be `success`, and `head_sha` must equal the latest source commit. If you
   cannot open the artifact or confirm which comparison the run reviewed, ask a
   maintainer. They can check the prepare manifest (`inputs/manifest.json`) from
   the same run.
2. **The review ran completely.** The health in the summary is `full`.
3. **Nothing is waiting for you.** There are no open review threads and no "Findings
   not posted inline".
4. **No resolved thread hides a finding.** If someone resolves a thread with the
   platform's button while reviews still report the finding, the thread stays resolved
   and the summary does not list it. In release 5.0.0 and earlier, this also happens
   when a finding returns after its thread was resolved automatically. Open
   `consensus.json` from the same run. On GitHub it is in the `ai-review-consensus`
   artifact. On GitLab it is in the artifacts of the `consensus_ai_review` job. A
   finding with `"decision": "surface"` still needs attention, unless someone with the
   required access settled it with `/ai-review wontfix` or `/ai-review refuted`. Use
   its title and file to find the thread. If you cannot open the artifact, ask a
   maintainer.

If any of these is not true, do not treat the change as clean.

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

## How to answer

- **You agree:** fix it and push. If the next review no longer finds the problem and
  enough reviewers completed, the thread is resolved for you. If the problem comes back
  later, the thread reopens.
- **The finding is wrong:** reply `/ai-review refuted` in its thread.
- **It is right, but you accept the risk:** reply `/ai-review wontfix` in its thread.

Put the command on its own line. It takes effect when the next review runs, not at
once. You need write access on GitHub or the Developer role on GitLab; otherwise ask
a maintainer.

Resolving a thread only with the platform's button is not remembered. If the next
review still finds the problem, the thread stays resolved. Reopen it with the
platform's button; `/ai-review reopen` does not reopen a thread in this case.

All commands and rules are in the
[finding lifecycle](reference/revision-lifecycle.md#human-dispositions).
