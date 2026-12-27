# Contributing

Use the canonical [development setup](docs/development/setup.md) and run:

```bash
make quality
```

That command is the same blocking gate used by CI; the setup guide lists what it
runs. The internal Python source is loaded directly from the checkout for
development; it is not an installable supported distribution.

Coding agents working in this repository should start from
[`AGENTS.md`](AGENTS.md).

Pull requests should:

- Summarize the change and link the relevant finding/spec when applicable.
- Primarily change one major boundary: input preparation, adapter execution,
  critique, consensus, posting/state, platform transport, release/supply chain,
  or documentation/tooling. If a change crosses boundaries, explain why it
  cannot be staged as contract, migration, and deletion.
- Separate policy decisions in behavior-changing cleanup from observational
  follow-ups. Add an abstraction only when it immediately removes duplication or
  implements an accepted ADR boundary.
- Add or update tests for behavior and contract changes.
- Update the canonical configuration/reference entry for new runtime controls.
- Keep examples immutable and mechanically parseable.
- Avoid exposing platform/provider credentials, CLI session material, prompts,
  proprietary source, or sensitive model output in logs and fixtures.
- Give temporary dual paths a deletion condition and register them in
  [temporary compatibility](docs/development/temporary-compatibility.md).
- Delete completed specs from the active spec directory after updating its
  index; git history retains them.

Adding a fourth first-party reviewer requires a new accepted
[ADR](docs/decisions/0003-product-invariants-and-complexity-envelope.md#decision)
first. Reviewer adapters must validate model/endpoint input, sanitize the child
environment, receive only their own credential, enforce the strongest available
read-only/no-shell policy, and produce schema-valid finding and critique
artifacts. Network egress limitations must be documented honestly.

Architecture, testing, and release guidance is indexed under
[docs/development/](docs/development/README.md).

## Writing docs

- Start with what the reader needs to do or know. Use short, plain sentences.
- Add to the page that owns the topic, and link to it from elsewhere.
- Describe current behavior. Mention an older release only while it still affects a
  migration, rollback, recovery, saved state, security, evidence or a
  [compatibility path](docs/development/temporary-compatibility.md). Other history
  belongs in the changelog.
- Name the test or script instead of retelling its cases.
- Keep dates, tested scope and limits on evidence and security claims.

## Candidate canary

The manually dispatched `Candidate Canary` workflow validates a source-bound
image pair against both public demo consumers before promotion or repinning:

| Platform | Demo consumer | Template source |
|---|---|---|
| GitHub | `seanleecoder/code-tribunal-demo` | protected `main` in this repository |
| GitLab | `seanleecoder/code-tribunal-demo`, project `84667714` | `seanleecoder/code-tribunal-ci-template`, project `84667707` |

Dispatch it from protected `main` with a full `runtime_source` commit and the
digest-pinned base and reviewer image references. The workflow rejects a source
that is not reachable from protected `main`, verifies both digests, OCI revision
labels, and provenance, and runs orchestration only from the protected checkout.
The candidate source is exercised only as an isolated same-repository demo
branch. The GitLab source branch is protected before its merge request opens.

Configure the `candidate-canary` GitHub environment with a required reviewer and
a deployment-branch policy that admits only `main`, then add two secrets:

- `CANDIDATE_CANARY_GITHUB_TOKEN`: a fine-grained personal access token whose
  repository access is only the GitHub demo, with read/write Actions, Contents,
  Pull requests, and Workflows permissions. The orchestrator authenticates its
  demo-branch push with this token through `gh`'s git credential helper.
- `CANDIDATE_CANARY_GITLAB_TOKEN`: a GitLab personal access token with `api`
  scope. It must reach both the demo and the template project, and GitLab cannot
  restrict a personal token to named projects, so it reaches every project its
  owner can.

Give both tokens an expiry of at most one year and rotate them before it lapses;
an expired token fails the campaign at its first demo call.

Provider credentials stay in the consumers, not in the orchestrator; both demo
consumers must provide `OPENROUTER_API_KEY` to their trusted review templates.
Their `AI_REVIEW_REVIEWERS` must not name an unknown seat, including the retired
`cursor`: prepare rejects it. `make demo-preflight` checks both.

Each selected campaign runs as one job per platform: create the demo change, run
the campaign's steps, clean up, and upload
`candidate-canary-<platform>-<campaign>-summary`. A failed cleanup fails the job.

The panel campaign executes the review panel once on each platform. On GitHub that is the run its pull request
starts; the canary's reusable-workflow copy ignores the demo's `AI_REVIEW_MANUAL`. Each
campaign enables
every seat (Claude, Codex, and OpenCode) with shipped default
effort, one review and one critique per seat. A pass requires all six stage results
on each platform, three resolution-eligible review seats, a full panel, a successfully posted
thread, and successful cleanup. Only redacted summaries are retained; model
bodies and credentials are never uploaded by the orchestration workflow. The
demo PR and MR are closed and temporary branches removed after diagnostics are
collected; their closed discussions and external run URLs remain available.

The `campaigns` input selects what runs. It defaults to `panel,lifecycle,hostile`:

- `panel`: the real three-seat review and critique above. It spends tokens.
- `lifecycle`: a zero-token mock Chain B on each platform, on its own temporary
  branch.
  - The canary installs the small caller and a candidate-pinned reusable workflow.
    The reusable workflow runs every seat in mock mode; a `mock_scenario` input
    passes from caller dispatch into `workflow_call`, so each step re-runs the
    same head without a commit.
  - Both platforms run the same steps: create on a modified file, changed body in
    place, `wontfix` (a `post_result` warning fails the step, which catches an
    expired resolve token) with an unchanged rerun, reopen, and a `blocker` thread
    that leaves the change mergeable. The rerun must skip the finding, mutate
    nothing, and keep the saved disposition and thread identity.
  - A step belongs here only if it makes a platform API call that no other step
    makes. The integration tests cover `refuted` and the stale-head no-op.
  - On GitLab the temporary template branch runs every seat in mock mode. The
    scenario is a temporary `AI_REVIEW_MOCK_SCENARIO` project variable on the demo,
    deleted at cleanup (so the canary's GitLab token needs Maintainer access).

- `hostile`: a zero-token GitLab hostile-MR probe.
  - It opens a merge request from an **unprotected** demo branch whose
    `.gitlab-ci.yml` includes the candidate template, overrides the image pins
    and a reserved job, and forges publication artifacts.
  - It passes when every protected credential is withheld (it reads presence
    lines only, never values), prepare fails closed with every later stage
    skipped, and the forgery goes unconsumed. Unit tests prove that
    `pipeline_trust.py` rejects the composition and accepts the documented
    direct-include example.
  - The image substitution itself is not asserted, because
    no in-pipeline check can stop a hostile author of the consumer CI file
    (see the [security model](docs/SECURITY_MODEL.md)).

Dispatch `campaigns=lifecycle,hostile` to validate posting, state, and the
credential boundary without spending tokens.

Do not rerun a green campaign for extra evidence. A failed campaign may be rerun
only after its diagnostics produce a concrete fix. This canary is a candidate
promotion gate, not an ordinary pull-request gate.

The `verify-candidate` job also uploads `candidate-canary-identity`, the tested
runtime source, image references and campaigns. A release's signed tag cites one
run, and publication accepts only a first attempt, so retry by dispatching a fresh
run rather than re-running failed jobs (see the
[release process](docs/development/release-process.md)).

## Compatibility boundary

The supported public surface, and the private seams that are deliberately not
compatibility surfaces, are defined in the
[architecture guide](docs/development/architecture.md#compatibility-boundary).
Do not add a wrapper to preserve a private seam.
