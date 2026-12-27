# Install Code Tribunal on GitLab

You keep the template in a protected project of your own and include it in the project to
review. The include alone is not safe: also
[protect the CI composition](#protect-the-ci-composition).

## Prerequisites

- A [verified release](README.md#find-and-verify-a-release), in the clone you verified.
- Permission to create a project, and to configure protected CI/CD variables and
  merge-request settings.
- An OpenRouter API key. Reviews send source code to OpenRouter and the model providers; read
  [data flow](../SECURITY_MODEL.md#data-flow) first.
- A GitLab project access token with `api` scope.

If you still use the child pipeline of a release before 3.0, follow the
[3.0 upgrade](../operations.md#upgrade-to-30) instead.

## Create the template project

In a separate project, people who open merge requests cannot change the template.

1. Create a project, for example `org/code-tribunal-ci`. Protect its default branch and let
   only trusted maintainers push or merge. Everyone who runs pipelines in the reviewed
   projects needs read access.
2. In your verified clone, clone the new project next to it and copy the template to the same
   path there. Replace the example URL with your project's:

   ```bash
   git clone https://gitlab.example.com/org/code-tribunal-ci.git ../code-tribunal-ci
   mkdir -p ../code-tribunal-ci/ai-review/ci
   git show "${TAG:?set TAG to the release you verified}:ai-review/ci/review.gitlab-ci.yml" \
     > ../code-tribunal-ci/ai-review/ci/review.gitlab-ci.yml
   ```

3. Commit it unchanged and push. Note the full commit SHA **of the template project**, not of
   the Code Tribunal release. The include and the audit below need it.

## Install the direct include

Copy the [example](examples/gitlab-direct.yml) and replace its project and SHA. Your `stages`
list needs an `ai_review` stage.

GitLab needs a merge-request rule
[in your own CI file](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/#configure-merge-request-pipelines).
`workflow: rules` applies to the whole pipeline, so choose the case that fits:

- **No other CI jobs:** use the example's rules. They allow only review pipelines, and stop
  push, tag and scheduled pipelines.
- **You already have workflow rules:** keep them and add the merge-request rule.
- **Other CI jobs but no workflow rules:** use these rules, which keep all your pipelines:

  ```yaml
  workflow:
    rules:
      - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
      - when: always
  ```

  A push to a branch with an open merge request can then start two pipelines. Keep any rule
  you have against duplicates.

## Protect the CI composition

Anyone who can edit the reviewed project's `.gitlab-ci.yml`, or set pipeline variables, can run
every stage on any image. No check inside the pipeline can prevent that
([why](../SECURITY_MODEL.md#trusted-ci-delivery-and-reviewer-credentials)). Set up both
controls:

1. **Keep the CI file out of authors' reach,** in one of two ways:
   - **An external CI file.** In **Settings → CI/CD → General pipelines → CI/CD configuration
     file**, set `.gitlab-ci.yml@group/protected-project`. Merge-request authors must not be
     able to push to that project, but users who run pipelines need read access.
   - **A pipeline execution policy in `override_project_ci` mode** that includes Code Tribunal
     and does not include the project's own `.gitlab-ci.yml`. An `inject_policy` (formerly
     `inject_ci`) policy is not enough: the project's own jobs still run and can read the
     credentials.
2. **Restrict pipeline variables,** because they can override the image pins. In
   **Settings → CI/CD → Variables**, set the minimum role to use pipeline variables to **No one
   allowed**, or to a role you trust as much as the template's maintainers. Treat schedules and
   trigger tokens that set variables the same way.

Without both, only code review of every CI change protects you, and an unprotected branch is
contained only because GitLab withholds protected variables from it.

**Audit the result** from a trusted checkout of Code Tribunal:

```bash
python scripts/pipeline_trust.py \
  path/to/.gitlab-ci.yml \
  --template-project org/code-tribunal-ci \
  --template-sha 1111111111111111111111111111111111111111
```

Never take the project or SHA from merge-request variables. Run the audit regularly, in a
protected scheduled pipeline or as a required check with its own approval rule, so that you
notice changes.

## Configure protected variables

In **Settings → CI/CD → Variables**, create these as **protected** variables:

| Name | Masked | Required | Purpose |
|---|---|---|---|
| `OPENROUTER_API_KEY` | yes | yes | Model calls of all three reviewers |
| `GITLAB_TOKEN` | yes | yes | Reads the change; posts threads and state; handles commands |
| `AI_REVIEW_MANUAL` | no | no | Exactly `true` makes the review an optional manual job in merge-request pipelines. `web` and `api` pipelines still start it at once |

On the same page, enable **Allow merge request pipelines to access protected variables and
runners**. GitLab then
[gives access](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/#control-access-to-protected-variables-and-runners)
only if the source and target branches are protected and in the same project, and the user who
starts the pipeline may push or merge to the target. Otherwise prepare fails.

**Choose your models.** The default models are cheap ones for testing the installation.
Before you rely on the reviews, set the model and effort of every seat from a
[production profile](../configuration.md#production-modeleffort-recommendations).

Set these and all other [settings](../configuration.md#environment-variables) as protected
project or group variables. Never set `AI_REVIEW_LOCAL_MOCK` or `AI_REVIEW_ALLOW_LOCAL_MOCK`:
they would replace real reviews with mock ones.

## Merge-request settings

**No merge check is required.** Code Tribunal never decides whether a change may merge.

- **Pipelines must succeed** is still useful. A failed `post_ai_review` job means that
  publishing or saving state failed, never that the review found something. Set
  `allow_failure: true` on that job if this should not block a merge.
- With `AI_REVIEW_MANUAL`, a merge request can be merged without a review.
- You can require resolved threads if you want them answered before a merge.

## First run and verification

Open a small merge request and check:

1. The stages ran in the order `prepare → review → critique → consensus → post`, from the
   protected template and with images pinned by digest.
2. All artifacts have the same run ID and configuration digest.
3. The bot wrote one summary note, which also holds the review state. Its health is `full`. If
   not, see [troubleshooting](../TROUBLESHOOTING.md).
4. `out/post/post_result.json` says `status: success`.
5. Running it again updates the threads and does not duplicate them.
6. Job logs and downloaded artifacts contain no credentials.

A summary without threads is normal: there may be nothing to report, or
[only one reviewer supported a finding](../reference/consensus.md#grouping-and-independent-support).

Before production use, work through the
[hostile merge request checklist](../evidence/RUNBOOK.md#gitlab-hostile-mr-checklist). Tests in
this repository cannot prove how your GitLab protects its variables.

Show your developers [reading a review](../reading-a-review.md).

## Source revision and snapshot

Prepare reviews the exact source commit of the merge request, and checks it again before it
finishes.

- **The commit must already be in the runner's repository.** Prepare does not fetch it. Very
  shallow clones, such as depth one, may lack it.
- **An outdated pipeline fails.** Start a new one on the current commit instead of retrying.
- **Merged-results pipelines and merge trains** review the source commit only, without changes
  from the target branch or other queued merge requests. A failure can remove the merge request
  from its train.
- **For `web` and `api` pipelines,** select the source branch and set `CI_MERGE_REQUEST_IID`.
  Other branches are not supported.
- **LFS files and submodules are not expanded.** Reviewers see LFS pointers and `.gitmodules`,
  even if your variables turn on LFS or submodules for the runner. Line endings and encodings
  stay as committed, and no repository hooks or filters run.

## Update or roll back

**To update,** read the **Upgrade** section of every release in between in the
[changelog](../../CHANGELOG.md). Copy the template of the new verified release into your template
project, then change the SHA in the include and the audit. Before 3.0, follow the
[3.0 upgrade](../operations.md#upgrade-to-30).

**To roll back,** restore the previous template SHA and rerun from prepare. Do not reuse
artifacts of the other version. Some rollbacks need
[more steps](../operations.md#upgrades-and-rollbacks).

## Uninstall

1. Remove the include, any `needs` or script that names `post_ai_review`, and the `ai_review`
   stage if nothing else uses it.
2. Delete the Code Tribunal variables.
3. If **Pipelines must succeed** is on, check that another pipeline still runs.

The threads and the summary note stay until you delete them.
