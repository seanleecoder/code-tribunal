# Evidence consumer projects

The Candidate Canary and the manual checks in [`RUNBOOK.md`](RUNBOOK.md) need real
consumer projects with real runners and protected credentials. Two long-lived,
operator-controlled, **public** scratch projects serve that purpose. They were used
for the whole 1.0.0 campaign and are the projects to reuse for every subsequent
release — re-creating them from scratch each release wastes hours and loses the
older-format threads that the body-refresh check depends on.

Deployment observations below are dated evidence, the latest from 2026-11-27, not
a fresh inspection of either service. Finished acceptance, adoption and rollback
runs are recorded in [this page at v4.0.0](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/docs/evidence/CONSUMER-PROJECTS.md). Before each campaign, run
`make demo-preflight` (step 0 of the
[per-release setup checklist](#per-release-setup-checklist)) for credentials and variables, and recheck by
hand what it does not inspect: branch protection, project settings and pins.

| Platform | Project | Role |
|---|---|---|
| GitHub | <https://github.com/seanleecoder/code-tribunal-demo> | consumer: workflow caller, secrets, repository variables |
| GitLab | <https://gitlab.com/seanleecoder/code-tribunal-demo> (project id `84667714`) | consumer: `.gitlab-ci.yml`, protected/masked variables, runner |
| GitLab | `seanleecoder/code-tribunal-ci-template` (project id `84667707`) | protected template project holding `ai-review/ci/` |

Both consumers are deliberately public and hold no proprietary content, which is why
naming them here does not violate the sanitization rule in
[`README.md`](README.md) — that rule exists to keep *private* consumer coordinates
out of this repository. Never record credential values, session material, or model
content from these projects regardless.

## GitHub consumer — `seanleecoder/code-tribunal-demo`

Public, default branch `main`. Contains a small `src/` + `tests/` Python fixture tree.
`.github/workflows/ai-review.yml` is the release-SHA caller from the
[GitHub installation guide](../getting-started/github.md), with inherited
secrets. The canary's temporary branches install their own caller and
candidate-pinned reusable workflow, independently of this resting deployment.

**Recorded configuration:**

- **Secrets:** `OPENROUTER_API_KEY`, `CURSOR_API_KEY`,
  `AI_REVIEW_GITHUB_RESOLVE_TOKEN`.
- **No branch ruleset and no required status check.** The "Require AI Review gate"
  ruleset (id `19420757`) was deleted on 2026-09-24, and the separate classic branch
  protection on `main`, which also required `gate`, had its required status checks
  removed on 2026-09-27; Code Tribunal informs and never gates merges. Classic
  protection otherwise remains (no force pushes, no deletions). `main` accepts direct pushes, but land a
  workflow adoption as a PR anyway so the caller runs once before it is merged.
- **Repository variables** (persisted): `AI_REVIEW_MANUAL=false` (the GitHub Chain B procedure re-runs automatic
  `pull_request` runs, which manual mode skips),
  `AI_REVIEW_REVIEWERS=claude, codex, opencode, cursor`, and model and effort
  variables for every seat, set to the shipped defaults as of 3.1.0. When a
  release changes a default, update them before the canary; canaries clear
  effort variables but retain model variables.
  That is the 3.1.x state. The Cursor seat is retired. Before the next candidate
  canary, on both consumers set the roster to `claude, codex, opencode` and delete
  `AI_REVIEW_CURSOR_MODEL` and `CURSOR_API_KEY`. The canary no longer checks that
  this key is withheld. Retired variables such as the per-seat
  `AI_REVIEW_*_ENABLED` flags and `AI_REVIEW_MERGE_GATE_ENABLED` are absent and
  must stay so: a current image fails at config load on any unknown `AI_REVIEW_`
  variable.
- **Mock variables were recorded absent**, which is the intended resting state.
  **Delete them again after every Chain B campaign.** The production caller
  exposes no mock switch; deterministic checks use the canary's temporary
  caller/reusable pair.

**What changes per release:** the caller's release SHA. Both image pins
live in the called workflow. Do not paste the reusable implementation into a
caller file; it has no automatic trigger. Temporary mock checks use the canary's
caller/reusable pair instead of enabling mocks through the production caller.

**Resting deployment:** as of 2026-11-27 `main` calls the reusable workflow at
`37b1fcca602b4c1b87d66285171822b9e9ed06c5` (`v3.1.1`), adopted by PR #62 (merge
`5f50d63`). The previous deployment was `v3.1.0` at `ef8a13b`, from PR #59.
This is recorded evidence, not a current pin recommendation.

### Branch and PR conventions

Evidence branches use an `evidence/` prefix, and the adoption PR a `chore/` prefix.
Existing branches, all worth keeping:

| Branch | Purpose |
|---|---|
| `evidence/chain-a-<R-short>` | real default-model panel (Chain A). One per release. |
| `evidence/chain-b-<R-short>` | deterministic mock lifecycle (Chain B). One per release. |
| `evidence/github-lifecycle` | original finding-lifecycle fixture |
| `evidence/github-revision-race`, `evidence/github-revision-staging`, `evidence/github-manifest-base`, `evidence/github-manifest-head` | SPEC-34 revision-boundary fixtures |
| `evidence/p0-template` | template-adoption fixture |
| `chore/adopt-canonical-workflow-<R-short>` | the repin PR; merged, not squashed |

Chain A and Chain B must use **separate** PRs and separate finding
identities: the real panel emits a model-authored finding whose identity you do not
control, so continuing it with the mock opens a new discussion instead of updating
one.

PRs #9, #10, #14, #18 and #25 were closed on 2026-11-15, before the 3.1.0
adoption. Each keeps its branch, comments and **v1** state ledger. A 3.x image
refuses that ledger, so [convert it](../operations.md#convert-a-v1-ledger)
before reopening one.

### Threads that must not be deleted

The posted-body refresh check needs a bot-authored thread created by an **older**
image. Preserve GitHub comment `3650942127` on the 1.0.0 Chain B PR #6
(created `2026-07-25 20:13:42`, `issue_id` shared with the GitLab note below). The
1.0.1 image refreshed it to `render-body.v3` and the 2.0.0 candidate to
`render-body.v4`. The 3.0 candidate at `e95335b` refreshed the same root in
[run 41345703863](https://github.com/seanleecoder/code-tribunal-demo/actions/runs/41345703863)
and skipped it as unchanged in
[run 41345948621](https://github.com/seanleecoder/code-tribunal-demo/actions/runs/41345948621).
The author, creation time and finding identity were preserved. State v2 now lives
in summary comment `6276182501`; retain the original v1 exports for rollback.
Run the next refresh with the
[body-format refresh](RUNBOOK.md#body-format-refresh) procedure on
`evidence/chain-b-88bc941`, after confirming its diff is still only the fixture.
Closing the PR is fine; deleting the comment or the branch is not.

## GitLab consumer — `seanleecoder/code-tribunal-demo`

Public, project id `84667714`. Recorded configuration:

- A runner.
- `OPENROUTER_API_KEY`, `CURSOR_API_KEY` and `GITLAB_TOKEN` (`api` scope), all
  **protected and masked**. Retired variables such as
  `AI_REVIEW_CRITIQUE_ENABLED`, the per-seat `AI_REVIEW_*_ENABLED` flags and
  `AI_REVIEW_MERGE_GATE_ENABLED` are absent and must stay so: a current image
  fails at config load on any unknown `AI_REVIEW_` variable.
- Protected, unmasked roster, model, and effort variables with the same values
  as the GitHub consumer's repository variables.
- **Pipeline variables are restricted** (minimum role "no one allowed", set on
  2026-11-15), the second control in
  [protect the CI composition](../getting-started/gitlab.md#protect-the-ci-composition).
  `web` and `api` pipelines therefore cannot supply `CI_MERGE_REQUEST_IID` or
  override the image pins. The CI file deliberately stays in the demo project,
  with no external CI configuration, because the hostile campaign must supply
  its own `.gitlab-ci.yml` on an unprotected branch.
- `only_allow_merge_if_pipeline_succeeds = true` — this is what withholds the merge
  (`detailed_merge_status: ci_must_pass`). `merge_method = merge`.
- **Mock variables absent.** `AI_REVIEW_LOCAL_MOCK`, `AI_REVIEW_ALLOW_LOCAL_MOCK`,
  and `AI_REVIEW_MOCK_SCENARIO` are all gone, which is the correct resting state.
  Re-verify before every Chain A run regardless — these are project-wide and sticky,
  and a stale `AI_REVIEW_LOCAL_MOCK=1` silently invalidates a real run.
- `.gitlab-ci.yml` on `main` is the documented
  [direct include](../getting-started/examples/gitlab-direct.yml) of the template
  at `0d34d2c0296032cbc43a47855feeb64757d3e8e5` (3.1.1), adopted by MR `!69`
  (merge `4587f6c`). The previous deployment was template `370da58` (3.1.0),
  from MR `!65`. The canary's temporary branches
  install a direct include at the candidate template SHA, independently of this
  resting deployment.

Before a direct-include panel or lifecycle campaign, confirm the demo's **Allow
merge request pipelines to access protected variables and runners** setting is
enabled and `main` remains
protected. The orchestrator protects each panel/lifecycle source branch; the
hostile source stays unprotected. `make demo-preflight` checks credential
inventory and flags, but does not inspect this project setting.

The **three GitLab pin variables** live in the template project's
`ai-review/ci/review.gitlab-ci.yml` `variables:` block, not in the consumer, and must
be replaced together: `AI_REVIEW_BASE_IMAGE`, `AI_REVIEW_REVIEWER_IMAGE`, and
`AI_REVIEW_TRUSTED_IMAGE_SHA`. Check their current values in the template project
before the repin; do not trust a value recorded here. Push the update
as a new template commit and then point the consumer's direct include at that new SHA.

**Two branch classes, and the distinction is load-bearing:**

- **Protected** scratch source branch for every lifecycle MR (Chain A and Chain B).
  The protected `GITLAB_TOKEN` injects only on protected refs; from an unprotected
  branch it is withheld and prepare fails before posting. Recorded protected branches:
  `main`, `evidence/chain-a-88bc941`, `evidence/chain-b-88bc941`,
  `evidence/gitlab-lifecycle`, `evidence/gitlab-symlink-containment`, and the five
  `evidence/p0-symlink-{relative,parent,dangling,directory,proc-environ}` branches.
  **Protect each new `evidence/chain-*` branch before opening its MR** — this is the
  single most common cause of a lifecycle chain failing for the wrong reason.
- **Unprotected** source branch (or a fork) for the hostile-MR probe, where the
  withholding *is* the result being measured. Recorded unprotected branches:
  `hostile/unprotected-88bc941`, `evidence/p0-hostile-forwarding`, and
  `evidence/gitlab-hostile-boundary`.

The `evidence/p0-symlink-*` branches already carry `120000` symlink tree entries —
reuse them rather than trying to create one through the commits API, which cannot make
a symlink entry. That is the recorded way to close the live symlink-variant gap
without SSH push access.

MR `!15` was closed on 2026-11-15 and keeps a **v1** state ledger; convert it as
described for the GitHub chains before reopening it. Do not delete the closed
fixture MRs, `!1`–`!12`, `!15` and `!21`–`!23`.

Mock toggles go in as **project** CI/CD variables, not manual "Run pipeline"
variables: project variables apply to push-triggered `merge_request_event`
pipelines, whereas manual variables are dropped by push-triggered pipelines and
would silently run real. Flip
`AI_REVIEW_MOCK_SCENARIO` by editing the project variable in place and re-triggering
with `POST /projects/84667714/merge_requests/:iid/pipelines` — never pipeline
*retry*, which only re-runs failed jobs and so does not re-drive prepare→post. Project variables are sticky and project-wide: delete them
before any Chain A run and after every Chain B campaign.

Preserve GitLab note `3601861614` on MR `!11` (created `2026-07-25 20:47:29`, updated
`20:59:24`) for the same body-refresh reason as the GitHub comment above. The 3.0
candidate refreshed it in place; see the
[preserved GitLab refresh fixture](#preserved-gitlab-refresh-fixture).

## Per-release setup checklist

0. Run `make demo-preflight` (read-only; needs authenticated `gh` and `glab`) and
   fix every `FAIL`. The docstring in `scripts/demo_preflight.py` lists what it
   checks, including leftover mock variables on **both** consumers.
1. Dispatch the [Candidate Canary](../../CONTRIBUTING.md#candidate-canary)
   against the new pair. It needs no repin: it pushes its own temporary branch and
   closes its PR/MR afterwards. Do not repin until it is green.
2. Point the GitHub caller to the reviewed release commit `P`. Copy the GitLab template from `P`
   with its three pin variables (`AI_REVIEW_BASE_IMAGE`, `AI_REVIEW_REVIEWER_IMAGE`,
   `AI_REVIEW_TRUSTED_IMAGE_SHA`) set to the tested pair.
   Confirm `AI_REVIEW_MERGE_GATE_ENABLED` is still absent from both consumers; it
   is retired and fails the run.
3. Land the GitHub adoption change as a PR and verify it using the
   [GitHub installation guide](../getting-started/github.md#first-run-and-verification).
   Use the temporary canary pair for deterministic mock checks; the persistent
   production caller exposes no mock switch.
4. Push the repinned template as a new commit to `code-tribunal-ci-template`, then
   point the consumer's direct include at that new SHA. A stale template pin
   means the evidence exercised the wrong images.
5. Confirm no GitHub ruleset requires the retired `gate` check (a leftover entry
   makes every PR unmergeable) and that GitLab
   `only_allow_merge_if_pipeline_succeeds` is still true. On GitLab that setting
   is what makes a *publication* failure withhold the merge; it says nothing
   about findings.
6. Protect the new `evidence/chain-*` GitLab branches before opening their MRs.
7. After any manual mock run, follow the
   [mock cleanup](RUNBOOK.md#the-deterministic-mock-reviewer).

### Preserved GitLab refresh fixture

MR `!11` retains root note `3601861614`, authored by bot `40508593` on
2026-07-25. The 3.0 candidate at `e95335b` refreshed it in place in
[pipeline 3015320769](https://gitlab.com/seanleecoder/code-tribunal-demo/-/pipelines/3015320769),
with one update, no creates and no warnings. Its
[unchanged rerun](https://gitlab.com/seanleecoder/code-tribunal-demo/-/pipelines/3015327225)
made no thread edits. State v2 reuses note `3601861625`. The fixture is closed,
its previous CI configuration is restored, and the temporary direct-include
refresh template branch is deleted. Preserve the root, branch and v1 exports;
adopt the current trusted topology before reopening the fixture again.
