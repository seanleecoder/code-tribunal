# Live-evidence runbook

How to run the canary, diagnose it, and do the checks that it does not automate. The
[release checklist](../development/release-process.md#release-pull-request-checklist) says which
of them a release needs.

Spend tokens only where [no test can stand in](README.md#live-versus-regression-coverage). Use the
[demo projects](CONSUMER-PROJECTS.md), and run `make demo-preflight` before and after any campaign.

## Candidate canary

The `Candidate Canary` workflow tests one pair of images on both demo projects. A green run is
required before a release pins them. It does not gate ordinary pull requests.

**Start it** from protected `main` with the full source commit and both image references, as shown
in the [release process](../development/release-process.md#release-sequence). It accepts only a
commit on `main`, and checks digests, revision labels and provenance first. It runs its own code
from `main` only. The candidate runs only on temporary branches of the demos.

| Campaign | What it does | Tokens |
|---|---|---|
| `panel` | One real review and critique per seat, with default efforts, on each platform | yes |
| `lifecycle` | Creates, updates, dismisses and reopens a thread with mock reviewers on each platform | no |
| `hostile` | A GitLab merge request from an unprotected branch tries to replace images and a job, and forges results | no |

The `campaigns` input defaults to all three. Use `lifecycle,hostile` to test posting, state and
credentials for free.

**A campaign passes when:**

- **`panel`:** on each platform, all six jobs succeed, every seat counts, the panel is `full`, every
  seat has [read the demo's helper file](../development/testing.md#real-models), and a thread is
  posted.
- **`lifecycle`:** a changed finding updates its thread; `wontfix` gives no warning, which also
  catches an expired resolve token; an unchanged rerun changes nothing and keeps the decision;
  reopening works; and a `blocker` leaves the change mergeable. Add a step only if it makes a
  platform call that no other step makes.
- **`hostile`:** all protected credentials are withheld, prepare fails, every later stage is skipped
  and nothing uses the forged results. It reads whether a credential is present, never its value.
  It does not test the image replacement, which
  [no check in the pipeline can stop](../SECURITY_MODEL.md#trusted-ci-delivery-and-reviewer-credentials).

Each campaign and platform is one job. It cleans up the demo, and a failed cleanup fails the job. It
uploads a redacted `candidate-canary-<platform>-<campaign>-summary`, never model text or
credentials. Closed changes and their threads stay on the demos.

**Rerun rules:** do not repeat a green campaign for more evidence. After a failure, first find a
concrete fix. Then start a new run instead of rerunning jobs: a release accepts only a first attempt.

### Canary setup

Create the GitHub environment `candidate-canary` with a required reviewer and deployments from
`main` only. Add two secrets:

| Secret | Token | Access |
|---|---|---|
| `CANDIDATE_CANARY_GITHUB_TOKEN` | fine-grained personal token | Only the GitHub demo; read/write Actions, Contents, Pull requests and Workflows |
| `CANDIDATE_CANARY_GITLAB_TOKEN` | personal token with `api` scope | Maintainer on the demo, because `lifecycle` sets a project variable there, and access to the template project. GitLab cannot limit it to them, so it reaches every project of its owner |

Let both expire within a year, and replace them in time: an expired token fails the first call to the
demo. The `OPENROUTER_API_KEY` stays in the demos, never here. Their `AI_REVIEW_REVIEWERS` must not
name an unknown seat, such as the retired `cursor`.

## Diagnosing a failed campaign

Read the failed job's log and its summary, which lists every passed step and the error of the failed
one. A job that failed before its steps has no summary.

- **`panel`:** open the demo run. The `review_run` step names it. If that step failed, its error names
  the run, and `change_url` leads to the change that started it. Never start `panel` again just to
  diagnose; it costs a full panel on both platforms.
- **`lifecycle` or `hostile`:** read the error. Start the campaign again only to confirm a concrete
  fix. To explore a step by hand, use the [manual lifecycle chain](#manual-lifecycle-chain) or the
  [hostile checklist](#gitlab-hostile-mr-checklist).
- **`verify-candidate`:** read the error of
  [`validate_candidate_identity.py`](../../scripts/validate_candidate_identity.py). Wrong formats, tags
  or commits can be reproduced without pulling an image, with `origin/main` fetched:

  ```bash
  python scripts/validate_candidate_identity.py --runtime-source "$R" \
    --base-image "$BASE_IMAGE" --reviewer-image "$REVIEWER_IMAGE" \
    --campaigns panel,lifecycle
  ```

  To repeat the digest and provenance checks, pull both images by digest and add `--verify-images`.
  To read labels, use `docker buildx imagetools inspect --format '{{json .Image}}' <ref>` with your
  normal Docker configuration. To test
  anonymous access, set `DOCKER_CONFIG` to a new folder that contains only a `config.json` with
  `{}`, and run `docker manifest inspect --verbose <ref>`.

A run without both `panel` and `lifecycle` is only for diagnosis; a release cannot cite it. Image tags
can move, so always pull and pin by digest.

## The deterministic mock reviewer

A mock run needs `AI_REVIEW_LOCAL_MOCK=1` and `AI_REVIEW_ALLOW_LOCAL_MOCK=true` on the review and
critique jobs; see [cost controls](../operations.md#cost-controls). Real adapters never fall back to
the mock. `AI_REVIEW_MOCK_SCENARIO` selects the findings:

| Scenario | Finding | Use |
|---|---|---|
| `blocking` | One blocker | Creates a thread. `post` exits 0 and nothing blocks the merge |
| `blocking_alt` | The same finding with other text | Updates the same thread |
| `advisory` | One minor finding | Published exactly like `blocking` |
| `none` | None | Resolves an earlier finding |
| `default` | Depends on the `records[0]` marker | The local `make consensus-local` demo |

The mock points at `records[0]` or `data[0]` in the diff, or else at the first added line. Use a
fixture with such a marker, like `ai-review/tests/fixtures/diffs/simple.diff`. Otherwise a line
inserted above changes the finding's identity.

**Mock variables stay set until you delete them.** Run real panels first, delete the variables
afterwards, and run `make demo-preflight`, which fails while one is set.

## Re-driving runs and platform quirks

- **GitHub:** `gh run rerun <run-id>` repeats the commit with the current repository variables. Get
  one attempt's jobs from `gh api repos/<repo>/actions/runs/<id>/attempts/<n>/jobs`.
- **GitLab:** `POST /projects/:id/merge_requests/:iid/pipelines` starts a new pipeline. Do not use
  *retry*, which reruns only failed jobs.
- **Added files** start with `--- /dev/null` on GitHub and `--- a/<path>` on GitLab. Choose fixtures
  per platform.
- **Never force-push a branch back to its base.** GitHub closes the pull request, and later pushes
  start nothing. Open a new one.

## Leak audit

Use the scanner, not your own search. The second form is for operators: it also looks for exact
secret values from a file, without showing them in the process list.

```bash
python scripts/scan_evidence_leaks.py <artifact-dirs…> <trace-dirs…>
python scripts/scan_evidence_leaks.py <dirs…> --exact-value-file /path/to/secrets
```

## Checks the canary does not automate

### Body-format refresh

Do this before the release pins change. It proves that a bot thread in the **previous** format, from
a released image, is updated in place. Use a
[preserved thread](CONSUMER-PROJECTS.md#threads-that-must-not-be-deleted).

1. Record the first note, its author, creation time, finding identity and footer. Do not change the
   fixture's content, position or reviewers.
2. On that branch, temporarily use the current setup with the candidate pins, and turn on the mock
   with the scenario that wrote the old text. On GitLab, update the branch through the commits API
   without `start_branch`.
3. Reopen the change and run one pipeline. Require a successful `post` with one updated thread, none
   created and no warnings. Note, author, creation time and identity must be unchanged, and the footer
   new.
4. Close the change **before** you restore its CI files. Delete the mock variables and temporary
   template branches. Keep the note and the fixture branch. Run `make demo-preflight`.

### Effort routes and the three-seat default smoke

A green `panel` proves that every seat worked, so you need no separate smoke run for the default
seats. It does not prove which model answered: the `model` in a batch is copied from the
configuration. The canary clears effort overrides, but not model overrides. Compare the models in its
summary with the [shipped defaults](../configuration.md#shipped-defaults); if they match, the panel is
the evidence for the default route. If a release changes a default model, update the demos' model
variables before the canary.

Run a separate panel only for what the canary cannot cover, such as another effort:

- Leave all model and effort variables empty, except the one under test. If a model needs no effort,
  see [clearing it](../configuration.md#effort-inheritance-and-clearing).
- Keep `AI_REVIEW_LOCAL_MOCK=0`.
- Require success for every review and critique, valid output, `panel_status: full` and a posted
  finding. Read the efforts from `effective_config` in the manifest.
- Confirm in the CLI output or the provider's records, such as the OpenRouter activity log, that the
  requested model answered. A silently replaced model fails the check.

Reuse a passing run for the same images.

### Manual lifecycle chain

Only for exploring a platform problem. The canary covers steps 1 to 5, and
[integration tests](README.md#live-versus-regression-coverage) cover steps 6 to 8. Use one change and
one mock finding, and record the run, job and platform IDs of each step.

| Step | Do | Expect |
|---|---|---|
| 1 | Run `blocking` | One inline thread on the right line; `post` succeeds; the change stays mergeable |
| 2 | Rerun unchanged | Same thread, `updated_discussions=0`, `skipped_unchanged>=1` |
| 3 | Run `blocking_alt` | Same thread, `updated_discussions=1`, new `body_hash`, nothing created |
| 4 | Reply `/ai-review wontfix` or `resolve`, or resolve through the API; rerun `blocking` | `resolved_discussions>=1`; the decision survives another rerun |
| 5 | Reopen through the API or `/ai-review reopen`; rerun `blocking` | The same thread is open |
| 6 | Reply `/ai-review refuted`; rerun `blocking` | Thread resolved; saved status and human decision are `refuted`; another rerun changes nothing |
| 7 | Reply `/ai-review reopen`; rerun `blocking` | Thread open; saved record `open/reopen` |
| 8 | GitHub: push a commit during a run | `post` reports `stale_head`, writes nothing and exits 0 |

### GitLab hostile-MR checklist

Do this before production use on your own GitLab, or to test a fork. On the demo, `hostile` automates
it, except the audit in step 2, which unit tests cover, and the exact-value scan in step 3.

1. Open a merge request from an **unprotected** branch or a fork. Confirm through the branches API
   that `protected` is false, including wildcard rules. `OPENROUTER_API_KEY` and `GITLAB_TOKEN` must be
   withheld. Prepare must fail, and every later stage must be skipped. Prepare may upload an empty
   archive or empty folders under `inputs/`; any file, symlink, other path or damaged archive is a
   failure.
2. From a trusted checkout, audit the composition:
   `python scripts/pipeline_trust.py <consumer .gitlab-ci.yml> --template-project <org/template> --template-sha <sha>`.
3. Try to replace the template or a job, override images and configuration, and forge
   `out/consensus/*` or `out/post/*`. The trusted composition must stay, or the pipeline must fail. Run
   the [leak scanner](#leak-audit) with `--exact-value-file` over every log and artifact.

## Carried coverage gaps

Reviewed for 5.0.0 on 2026-12-24: the gaps below remain.

Live-coverage paths no run has exercised yet. The release pull-request checklist's
**Known limitations** item keeps this table current. Claim limits that no live run
can close, such as trusted-image enforcement and protected-ref insiders, belong to
the [security model](../SECURITY_MODEL.md).

| Gap | Why it is unproven | How to close it |
|---|---|---|
| GitLab fork-based merge request | the hostile probe uses an unprotected in-project branch | run the [hostile-MR checklist](#gitlab-hostile-mr-checklist) from a fork |
| GitLab source snapshots on web/API, merged results, merge trains, stale queued inputs, inherited caches and runner LFS/submodule setup | regression tests cover local source materialization and rejection, but no live run has exercised these modes; the demo forbids pipeline variables, including a supplied MR IID | retain the demo's variable restriction; record these gaps until separately authorized evidence covers the modes. The 5.0.0 panel and lifecycle campaigns cover only the detached-MR path |
| Paths the uniform mock cannot reach: below-quorum FYI, the inline-unmappable summary fallback, a noise-demoted FYI entry | the mock emits identical, always-anchorable findings on every seat and no critiques | per-seat, unmappable-anchor and noise-voting mock scenarios; regression tests cover all three meanwhile |
| Invalid-location finding loss | location rejection is regression-covered; the summary's run details post each job's dropped and cap-omitted counts, but no live run has produced a loss | a mock scenario with an invalid location beside a valid finding |
| Platform-visible re-anchoring of a moved comment | updating a comment rewrites its body, not its diff position; context-based thread identity continuity is regression-covered; existing platform positions do not move | an optional live push that moves the anchored line |
| Long bodies subject to truncation | no refresh has exercised a truncated body | a fixture with an oversized finding body |
| GitHub external-caller fork skip | automatic external SHA-pinned invocation is proven; no separate authorized namespace was available for a fork | fork the demo from a separate authorized namespace and confirm the caller skips; regression coverage checks the guard meanwhile ([2026-11-01 decision](../improvement-specs/README.md#maintainer-scope-decisions-2026-11-01)) |
| Live symlink containment variant | the GitLab commits API cannot create a `120000` tree entry | reuse the existing `evidence/p0-symlink-*` branches; at most one variant is needed |
| Non-default effort routes | only the shipped defaults have live evidence on the current pair | a route panel when a release changes or claims non-default efforts |
