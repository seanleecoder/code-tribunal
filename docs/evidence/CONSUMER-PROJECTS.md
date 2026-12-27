# Evidence consumer projects

The canary and the [manual checks](RUNBOOK.md) use long-lived public demo projects. Reuse them for every
release: new ones would lack the old threads that the body-format refresh needs.

| Platform | Project | Role |
|---|---|---|
| GitHub | <https://github.com/seanleecoder/code-tribunal-demo> | Consumer |
| GitLab | <https://gitlab.com/seanleecoder/code-tribunal-demo> (project `84667714`) | Consumer |
| GitLab | `seanleecoder/code-tribunal-ci-template` (project `84667707`) | Protected template project |

They are public and contain nothing proprietary, so they may be named here. Never record their
credentials, session files or model output.

What follows was recorded up to 2026-12-24 and may have changed. Finished acceptance, adoption and
rollback runs are in
[this page at v4.0.0](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/docs/evidence/CONSUMER-PROJECTS.md).
Before a campaign, run `make demo-preflight`, and check by hand what it does not: branch protection,
project settings and pins.

## Both consumers

- Model and effort variables are set for every seat, to the shipped defaults of 3.1.0, and
  `AI_REVIEW_REVIEWERS=claude,codex,opencode`. If a release changes a default, update them before the
  canary, which clears effort variables but keeps model variables.
- **Mock variables must be absent** except during a manual mock run: `AI_REVIEW_LOCAL_MOCK`,
  `AI_REVIEW_ALLOW_LOCAL_MOCK` and `AI_REVIEW_MOCK_SCENARIO`. A forgotten one silently turns a real run
  into a mock run.
- Retired variables must stay absent: `AI_REVIEW_CURSOR_MODEL`, `AI_REVIEW_CRITIQUE_ENABLED`,
  `AI_REVIEW_*_ENABLED` and `AI_REVIEW_MERGE_GATE_ENABLED`. On GitLab, an unknown variable fails the run.
- The canary installs its own caller, workflow or template on temporary branches. It does not use the
  deployments below.

## GitHub consumer — `seanleecoder/code-tribunal-demo`

- **Deployment on 2026-12-24:** `main` calls `e12b02a519dc42e9b2589798f45fc12c1deeac36` (`v5.0.0`), from
  PR #77 (merge `ff898b7`). Before that: `v4.0.0` at `e0d1361`, from PR #71.
- **Secrets:** `OPENROUTER_API_KEY` and `AI_REVIEW_GITHUB_RESOLVE_TOKEN`.
- **`AI_REVIEW_MANUAL=false`**, because the manual lifecycle check reruns automatic runs.
- **No required status check** since 2026-09-27. `main` still forbids force pushes and deletion. It accepts
  direct pushes, but use a pull request to adopt a release, so that the caller runs once before the merge.
- The caller has no mock switch. Use the canary for mock checks.

### Branch and PR conventions

Use the real panel (Chain A) and the mock lifecycle (Chain B) on **separate** pull requests. The mock cannot
continue a thread that a real model started.

Keep these branches:

| Branch | Purpose |
|---|---|
| `evidence/chain-a-<R-short>`, `evidence/chain-b-<R-short>` | Real panel and mock lifecycle, one each per release |
| `evidence/github-lifecycle` | First lifecycle fixture |
| `evidence/github-revision-race`, `evidence/github-revision-staging`, `evidence/github-manifest-base`, `evidence/github-manifest-head` | Revision fixtures |
| `evidence/p0-template` | Template adoption fixture |
| `chore/adopt-canonical-workflow-<R-short>` | Release adoption; merge it, do not squash |

PRs #9, #10, #14, #18 and #25 were closed on 2026-11-15 and still hold **v1** state, which current images
refuse. [Convert it](../operations.md#convert-a-v1-ledger) before you reopen one.

### Threads that must not be deleted

The [body-format refresh](RUNBOOK.md#body-format-refresh) needs threads that an **older** image wrote. Never
delete these threads or their branches, and keep the exported v1 state for a rollback. Closing the changes is
fine.

| | GitHub | GitLab |
|---|---|---|
| Change | PR #6, branch `evidence/chain-b-88bc941` | MR `!11` |
| First note | `3650942127` | `3601861614`, by bot `40508593` |
| Created | `2026-07-25 20:13:42` | `2026-07-25 20:47:29` |
| State note | `6276182501` | `3601861625` |
| Refreshed by the 3.0 candidate `e95335b` | [run 41345703863](https://github.com/seanleecoder/code-tribunal-demo/actions/runs/41345703863) | [pipeline 3015320769](https://gitlab.com/seanleecoder/code-tribunal-demo/-/pipelines/3015320769) |
| Unchanged rerun | [run 41345948621](https://github.com/seanleecoder/code-tribunal-demo/actions/runs/41345948621) | [pipeline 3015327225](https://gitlab.com/seanleecoder/code-tribunal-demo/-/pipelines/3015327225) |

Both refreshes kept the author, creation time and finding identity, which the two threads share. On GitHub, the
1.0.1 image had already refreshed the thread to `render-body.v3`, and the 2.0.0 candidate to `render-body.v4`.

Before the next refresh, confirm that the GitHub branch still contains only the fixture. MR `!11` is closed with
its old CI configuration, so give it the current setup before you reopen it.

## GitLab consumer — `seanleecoder/code-tribunal-demo`

- **Deployment on 2026-12-24:** `main` includes the template at
  `80954a872e65babad3e9dad65606433fea56d338` (5.0.0), from MR `!85` (merge `67a46e2`). Before that:
  template `8678cb2` (4.0.0), from MR `!77`.
- **Variables:** `OPENROUTER_API_KEY` and `GITLAB_TOKEN` (`api` scope) are protected and masked. The roster,
  model and effort variables are protected.
- **Pipeline variables:** "no one allowed" since 2026-11-15, as
  [protect the CI composition](../getting-started/gitlab.md#protect-the-ci-composition) asks. So `web` and `api`
  pipelines cannot name a merge request. The CI file stays in the project on purpose, because `hostile` must
  supply its own.
- **Merging:** `only_allow_merge_if_pipeline_succeeds = true` and `merge_method = merge`.
- **Check by hand before a campaign:** **Allow merge request pipelines to access protected variables and
  runners** is on, and `main` is protected.

**Protect each lifecycle branch before you open its merge request.** Otherwise GitLab withholds `GITLAB_TOKEN`
and prepare fails. This is the most common mistake. The canary protects its own branches.

| Class | Branches |
|---|---|
| Protected | `main`, `evidence/chain-a-88bc941`, `evidence/chain-b-88bc941`, `evidence/gitlab-lifecycle`, `evidence/gitlab-symlink-containment`, `evidence/p0-symlink-{relative,parent,dangling,directory,proc-environ}` |
| Unprotected on purpose, for hostile checks | `hostile/unprotected-88bc941`, `evidence/p0-hostile-forwarding`, `evidence/gitlab-hostile-boundary` |

- The `evidence/p0-symlink-*` branches contain real symlinks (`120000`), which the commits API cannot create.
  Reuse them for a live symlink test.
- MR `!15` was closed on 2026-11-15 and holds **v1** state; [convert it](../operations.md#convert-a-v1-ledger)
  before you reopen it.
- Do not delete the closed merge requests `!1`–`!12`, `!15` and `!21`–`!23`.
- **For a manual mock run,** set the mock variables as **project** variables. Manual pipeline variables do not reach
  pipelines started by a push, which would silently run for real. To change the scenario, edit the variable and
  [start a new pipeline](RUNBOOK.md#re-driving-runs-and-platform-quirks). Delete the variables afterwards.

## Per-release setup checklist

1. Run `make demo-preflight` and fix every `FAIL`. It needs `gh` and `glab` with a login, and changes nothing.
2. Run the [canary](RUNBOOK.md#candidate-canary). It needs no new pins on the demos. Do not change them until it
   is green.
3. **GitHub:** open a pull request that points the caller to `P`. Check it with the
   [installation guide](../getting-started/github.md#first-run-and-verification), then merge. Never copy the
   reusable workflow into the caller.
4. **GitLab:** copy the template from `P` into `code-tribunal-ci-template` as a new commit. Check that its three
   pins, `AI_REVIEW_BASE_IMAGE`, `AI_REVIEW_REVIEWER_IMAGE` and `AI_REVIEW_TRUSTED_IMAGE_SHA`, are the tested ones.
   Then point the consumer's include to that commit. An old pin means that you test the wrong images.
5. Confirm that no GitHub ruleset requires the retired `gate` check, which would block every pull request, and
   that `only_allow_merge_if_pipeline_succeeds` is still true on GitLab. It stops a merge when publishing fails,
   not when there are findings.
6. Protect new `evidence/chain-*` branches on GitLab before you open their merge requests.
7. After a manual mock run, [delete the mock variables](RUNBOOK.md#the-deterministic-mock-reviewer).
