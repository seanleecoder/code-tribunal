# Install Code Tribunal on GitHub

This installs reviews for pull requests from branches of the same repository. Pull requests
from external forks are skipped, because GitHub gives them no provider secrets.

## Prerequisites

- GitHub Actions, and permission to add workflows, Actions secrets and variables.
- An OpenRouter API key. Reviews send source code to OpenRouter and the model providers; read
  [data flow](../SECURITY_MODEL.md#data-flow) first.
- The commit of a [verified release](README.md#find-and-verify-a-release).

If you still use the copied workflow of a release before 3.0, follow the
[3.0 upgrade](../operations.md#upgrade-to-30) instead.

## Install the workflow

Create `.github/workflows/ai-review.yml` in your repository. It calls the
[reusable workflow](../../.github/workflows/ai-review-reusable.yml):

```yaml
name: AI Review
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
  workflow_dispatch:
    inputs:
      pr_number:
        description: Pull request number to review
        required: true
        type: string
permissions:
  contents: read
  pull-requests: write
  issues: write
jobs:
  ai-review:
    uses: seanleecoder/code-tribunal/.github/workflows/ai-review-reusable.yml@FULL_RELEASE_COMMIT_SHA
    with:
      pr_number: ${{ inputs.pr_number || '' }}
    secrets: inherit
```

Replace `FULL_RELEASE_COMMIT_SHA` with the commit of your verified release. It pins the actions
and both images. Never use an unreviewed branch, and never change the trigger to
`pull_request_target`. Allow the reusable workflow in your repository's Actions settings.

`secrets: inherit` works only within one organization or enterprise. Otherwise, pass the
secrets by name:

```yaml
    secrets:
      OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}
      AI_REVIEW_GITHUB_RESOLVE_TOKEN: ${{ secrets.AI_REVIEW_GITHUB_RESOLVE_TOKEN }}
```

## Configure credentials and variables

In **Settings → Secrets and variables → Actions**, create:

| Kind | Name | Required | Purpose |
|---|---|---|---|
| Secret | `OPENROUTER_API_KEY` | yes | Model calls of all three reviewers |
| Secret | `AI_REVIEW_GITHUB_RESOLVE_TOKEN` | in organizations, or if the built-in token is rejected | Resolves and reopens threads, and checks who may use commands |
| Variable | `AI_REVIEW_MANUAL` | no | Exactly `true` turns off automatic reviews; start them with **Run workflow** |

GitHub supplies `GITHUB_TOKEN`, which posts the comments and state.

**The resolve token** is a fine-grained token for this repository only, with Pull requests
read/write and
[Metadata read](https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user).
Your organization may have to approve it. In a repository owned by a user, the owner's
commands work without it.

**Choose your models.** The default models are cheap ones for testing the installation.
Before you rely on the reviews, set the model and effort of every seat from a
[production profile](../configuration.md#production-modeleffort-recommendations).

Set these and all other [settings](../configuration.md#environment-variables) as Actions
variables of the calling repository or its organization. `env` in the calling workflow
[has no effect](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations).

## Branch protection

**No status check is required.** Code Tribunal never decides whether a change may merge.

You can require the check `ai-review / post` to see that a review was published. The name
starts with the job ID of your caller. Two limits apply:

- It says nothing about findings: `post` succeeds even with a `blocker`.
- It does not cover a run whose `prepare` was skipped or failed, because `post` does not run
  then.

You can also turn on `Require conversation resolution` if you want threads answered before a
merge.

## First run and verification

Open a small pull request from a branch of the same repository, and check:

1. The `prepare`, reviewer, `consensus` and `post` jobs ran, and each left its artifacts,
   starting with `ai-review-inputs`.
2. `github-actions[bot]` wrote one summary comment. It also holds the review state.
3. The summary's health is `full`. If not, see [troubleshooting](../TROUBLESHOOTING.md).
4. `out/post/post_result.json` says `status: success`.
5. Running it again updates the threads and does not duplicate them.

A summary without threads is normal: there may be nothing to report, or
[only one reviewer supported a finding](../reference/consensus.md#grouping-and-independent-support).

Show your developers [reading a review](../reading-a-review.md). The
[evidence index](../evidence/README.md) lists what has been tested live.

## Update or roll back

**To update,** read the **Upgrade** section of every release in between in the
[changelog](../../CHANGELOG.md), then change the commit in `uses:` to the new verified release.
Before 3.0, follow the [3.0 upgrade](../operations.md#upgrade-to-30).

**To roll back,** restore the previous commit and start a new run. Do not reuse artifacts of
the other version. Some rollbacks need [more steps](../operations.md#upgrades-and-rollbacks).

## Uninstall

1. If a rule requires `ai-review / post`, remove it, or merges stay blocked.
2. Delete `.github/workflows/ai-review.yml` and the Code Tribunal secrets and variables.

The comments stay until you delete them.
