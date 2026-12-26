# Reading a Code Tribunal review

Code Tribunal reviewed your pull request or merge request. This page explains what
it posted and how to answer.

## What it means

- **A thread** is a concern that at least two AI reviewers support independently. It
  is worth checking, but it can be wrong.
- **Nothing here blocks your merge.** Severity, including `BLOCKER`, describes impact
  only. Your repository may have its own rule that threads must be resolved.
- **The summary comment** starts with the review health and lists findings that
  were not posted as threads:
  - **Findings not posted inline** have as much support as a thread. Check them too.
  - **Advisory (FYI) findings** are less certain.

  If there are no threads, treat the change as clean only if the health is `full`
  and there are no "Findings not posted inline".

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
  enough reviewers completed, the thread is resolved for you.
- **The finding is wrong:** reply `/ai-review refuted` in its thread.
- **It is right, but you accept the risk:** reply `/ai-review wontfix` in its thread.

Put the command on its own line. It takes effect when the next review runs, not at
once. You need write access on GitHub or the Developer role on GitLab; otherwise ask
a maintainer. Resolving a thread only with the platform's button is not remembered,
so the finding can come back.

All commands and rules are in the
[finding lifecycle](reference/revision-lifecycle.md#human-dispositions).
