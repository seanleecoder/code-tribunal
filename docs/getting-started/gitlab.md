# Install Code Tribunal on GitLab

Install Code Tribunal with a direct include and
[protect its composition](#protect-the-ci-composition).

## Prerequisites

- A [verified release](README.md#find-and-verify-a-release).
- Permission to create a GitLab project for the template.
- Permission to configure protected CI/CD variables and merge-request settings.
- An OpenRouter API key. Reviews send source code to
  OpenRouter and the model providers; read
  [data flow](../SECURITY_MODEL.md#data-flow) first.
- A GitLab project access token with `api` scope.

## Create the template project

The template lives in its own GitLab project, so that people who open merge
requests cannot change it.

1. Create a project, for example `org/code-tribunal-ci`. Protect its default
   branch and let only trusted maintainers push or merge. Everyone who runs
   consumer pipelines needs read access.
2. In your verified clone, clone the new project next to it and copy the template
   to the same path there. Replace the example URL with your project's:

   ```bash
   git clone https://gitlab.example.com/org/code-tribunal-ci.git ../code-tribunal-ci
   mkdir -p ../code-tribunal-ci/ai-review/ci
   git show "${TAG:?set TAG to the release you verified}:ai-review/ci/review.gitlab-ci.yml" \
     > ../code-tribunal-ci/ai-review/ci/review.gitlab-ci.yml
   ```

3. Commit it unchanged and push. Note the full commit SHA **of the template
   project**, not of the Code Tribunal release. The include and the audit command
   below both need it.

## Install the direct include

Copy the tested [direct include example](examples/gitlab-direct.yml) and replace
the example project and SHA. Ensure the consumer pipeline declares an
`ai_review` stage if its stage list does not already include one.

GitLab requires a merge-request rule
[directly in the consumer CI file](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/#configure-merge-request-pipelines),
even when the included jobs already have matching rules. The standalone example's
`workflow: rules` permits MR pipelines and `web`/`api` reviews when
`CI_MERGE_REQUEST_IID` is supplied. Workflow rules control the entire pipeline:
copying this block also prevents push, tag, and scheduled pipelines for the
consumer's other jobs.

For a consumer with existing workflow rules, add the merge-request rule while
retaining the rules its other jobs need. For a consumer with other CI jobs but
**no explicit workflow**, preserve its existing pipeline sources with:

```yaml
workflow:
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - when: always
```

The final rule keeps other pipeline sources eligible, including push, tag,
schedule, `web`, and `api`. Each job's rules still determine whether it runs;
Code Tribunal's jobs run only for their supported review sources. A push to a
branch with an open MR can create both branch and MR pipelines with this
permissive workflow. Retain any existing policy for avoiding duplicate pipelines
when adding the MR rule.

## Source revision and snapshot

Prepare builds a temporary checkout of the MR's exact source commit from Git
objects already available in the runner repository. It validates that checkout
before collecting the diff and again before publishing the input manifest. It
does not copy the runner's working-tree files or fetch missing commits.

Detached MR pipelines must still match the selected source head. A delayed or
retried pipeline for an older head fails prepare; start a new pipeline on the
current revision. Merged-results and merge-train pipelines review the source
commit, including none of the target-only or other queued MRs' files. Their
source commit must be locally available: depth-one or other synthetic histories
may lack it. Prepare reports the pipeline type and selected SHA on failure.

For `web` and `api` reviews, select the MR source ref and supply its IID through
your trusted composition. Success from an unrelated ref is conditional on local
object availability and is not a supported provisioning method. Keep the
[pipeline-variable restrictions](#protect-the-ci-composition); unprotected refs
and forks receive no protected credentials. Missing source objects or
invalid bindings fail the pipeline, and a failed merge-train pipeline can remove
the MR from its train under GitLab's normal behavior.

Prepare declares an empty cache, and the template defaults disable the runner's
LFS hydration and submodule initialization. Project, group and pipeline CI/CD
variables take precedence over those job-level defaults, so a higher-precedence
`GIT_LFS_SKIP_SMUDGE` or `GIT_SUBMODULE_STRATEGY` can re-enable either in the
runner checkout. Snapshots are unaffected by such overrides: they contain
committed LFS pointer files and superproject files, including `.gitmodules`;
expanded LFS objects and submodule worktrees are not included. Repository attributes do not change committed line endings,
encodings, or identifiers in the snapshot. These rules also apply when the runner
reuses a working directory.
No repository hooks or custom filters run while creating the isolated checkout.

## Protect the CI composition

Anyone who can edit the consumer `.gitlab-ci.yml`, or set pipeline variables,
can run every stage on an arbitrary image, and no check inside the pipeline can
prevent it; the
[security model](../SECURITY_MODEL.md#trusted-ci-delivery-and-reviewer-credentials)
explains why. Configure both controls:

1. **Keep the composition out of authors' reach.** Use one of:
   - **A protected external CI configuration file.** In **Settings → CI/CD →
     General pipelines → CI/CD configuration file**, set
     `.gitlab-ci.yml@group/protected-project` so the composition lives in a
     project merge-request authors cannot push to. Users who run pipelines need
     read access to that project.
   - **A pipeline execution policy in `override_project_ci` mode** whose policy
     configuration includes Code Tribunal and does not re-include the project's
     own `.gitlab-ci.yml`.

   An `inject_policy` (formerly `inject_ci`) policy is not sufficient: the
   project's own jobs still run beside the injected ones and can read the
   protected credentials.
2. **Restrict pipeline variables.** In **Settings → CI/CD → Variables**, set the
   minimum role to use pipeline variables to **No one allowed**, or to a role you
   trust as much as the template project's maintainers. Treat pipeline schedules
   and trigger tokens that set variables the same way. The template's `web` and
   `api` rules run on a caller-supplied `CI_MERGE_REQUEST_IID`, and a pipeline
   variable overrides its image pins.

Without these controls, the composition is protected only by code review of
every change to the CI file, and an unprotected-branch merge request is
contained only because GitLab withholds protected variables from it.

Audit the composition from a trusted checkout:

```bash
python scripts/pipeline_trust.py \
  path/to/.gitlab-ci.yml \
  --template-project org/code-tribunal-ci \
  --template-sha 1111111111111111111111111111111111111111
```

Supply the expected project and SHA as operator-controlled arguments, never
merge-request variables. Run the auditor from a protected scheduled pipeline or
as a required check owned by an approval rule, not only ad hoc, so that drift in
the composition is noticed without someone remembering to look.

A deployment that still uses the child pipeline of a release before 3.0 follows
the [3.0 upgrade](../operations.md#upgrade-to-30).

## Configure protected variables

In **Settings → CI/CD → Variables**, configure:

| Name | Masked | Protected | Required | Purpose |
|---|---:|---:|---:|---|
| `OPENROUTER_API_KEY` | yes | yes | yes | Reviewer provider calls |
| `GITLAB_TOKEN` | yes | yes | yes | Prepare, discussions, state, and commands |
| `AI_REVIEW_REVIEWERS` | no | yes | optional | Leave unset. A panel needs all three seats, so the only accepted roster is `claude,codex,opencode`, which is the default |
| `AI_REVIEW_MANUAL` | no | yes | optional | Exact `true` makes `prepare_ai_review` an optional manual job in merge-request pipelines, so the review waits until someone starts it. Supported `web` and `api` pipelines start the review automatically when the caller supplies `CI_MERGE_REQUEST_IID` |

For automatic MR reviews, enable **Allow merge request pipelines to access
protected variables and runners** under **Settings → CI/CD → Variables**.
GitLab requires protected source and target branches in the same project, and
the triggering user needs push/merge access to the target branch. See
[protected-resource access](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/#control-access-to-protected-variables-and-runners).
An unprotected source ref receives no protected credentials, so prepare fails.

Configure runtime overrides, listed in the
[environment reference](../configuration.md#environment-variables), as protected
project/group variables so prepare records them in the resolved configuration.
GitLab variable precedence can override the template's
`AI_REVIEW_LOCAL_MOCK: "0"`, so never set `AI_REVIEW_LOCAL_MOCK` or
`AI_REVIEW_ALLOW_LOCAL_MOCK` on the project. State-load failures always stop
prepare.

The shipped default models are inexpensive ones for checking that the installation
works. Before you rely on the reviews, choose a
[production profile](../configuration.md#production-modeleffort-recommendations) and
set both the model and the effort for every seat.

## Merge-request settings

**Code Tribunal is informational and requires no merge check.** It publishes
review threads and a summary; it never decides whether a change may merge.

**Pipelines must succeed** remains worth enabling, but understand what it covers
here: a failed `post_ai_review` job means publication or state persistence
failed, not that the review found something. Findings of any severity leave the
job green. If you would rather a publication failure not block, the consuming
project can mark the job `allow_failure: true`.

Setting `AI_REVIEW_MANUAL` to exact `true` makes the entry job non-blocking
manual in merge-request pipelines, so the review may not run at all on a given
merge request.

Requiring unresolved threads to be resolved before merge is a supported project
policy if you want posted threads acknowledged, but it is your policy — the
template neither sets it nor depends on it.

## First run and verification

Open a small merge request and verify:

1. The `prepare → review → critique → consensus → post` dependency chain
   uses the protected template and digest-pinned images.
2. Artifacts contain a single run ID and matching effective-config digest.
3. The bot creates or updates state and finding discussions without duplicates.
4. `out/post/post_result.json` reports `status: success` and `post_ai_review`
   succeeded. A `blocker` finding posts a thread and does not fail the job.
5. Job traces and downloaded artifacts contain no credential values.

Every published run creates or refreshes one summary note, headed by the review
health. Seeing a green pipeline with a summary note and no discussions is
normal: findings may all be FYI, or a surfaced finding may use summary fallback
when a discussion cannot be posted. See the
[surfacing rule](../reference/consensus.md#grouping-and-independent-support).
Check the health headline to tell a clean change from a panel that lost seats.

Before a production rollout, execute the hostile-MR checklist in the
[evidence runbook](../evidence/RUNBOOK.md#gitlab-hostile-mr-checklist). Repository-only tests do not
prove protected-variable behavior in a particular GitLab deployment.

Point developers to [reading a review](../reading-a-review.md).

## Update or roll back

Change the template SHA only after reviewing the target revision and its image
pins. Read the **Upgrade** section of every release in between in the
[changelog](../../CHANGELOG.md) first. Upgrading from a release before 3.0 follows the
[3.0 upgrade](../operations.md#upgrade-to-30). A rollback restores the previous
template SHA and reruns prepare; never feed artifacts created by one source or
configuration into another. Some rollbacks need
[extra steps](../operations.md#upgrades-and-rollbacks).

## Uninstall

Remove the include, remove `ai_review` from a consumer-only stage
list if unused, delete Code Tribunal variables, and review whether **Pipelines
must succeed** still has another required pipeline. Also delete any custom
`needs` or script still referring to `post_ai_review`. Existing discussions and
the summary note, which holds the review state, remain until removed under
project policy.
