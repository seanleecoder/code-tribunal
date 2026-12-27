# Live evidence

Live runs complement the tests; they do not replace them. In anything you publish from a live run,
include only cleaned identifiers, digests, outcomes and audit results. Never publish credentials,
CLI session files, private project names, proprietary source or sensitive model content.

- [Runbook](RUNBOOK.md): the canary, diagnosis, manual checks and
  [coverage gaps](RUNBOOK.md#carried-coverage-gaps).
- [Consumer projects](CONSUMER-PROJECTS.md): the public demo projects and their setup.

**Per release,** the evidence is the signed tag, the canary run that the release notes cite, and
that run's verdicts; see the [release process](../development/release-process.md). Releases up to
2.0.3 have generated records at their tags, for example
[`v2.0.3:release/`](https://github.com/seanleecoder/code-tribunal/tree/v2.0.3/release) and
[`v2.0.3:docs/evidence/`](https://github.com/seanleecoder/code-tribunal/tree/v2.0.3/docs/evidence).

## Live versus regression coverage

Live runs cost tokens and quota, so they cover only what a test cannot prove.

| Behavior | Proven by |
|---|---|
| Image identity, revision labels, provenance | canary `verify-candidate` |
| Real review and critique by every seat on both platforms | canary `panel` |
| Threads and state on the real platform APIs | canary `lifecycle` with mock reviewers; `test_post.py`, `integration/test_publish_e2e.py`, `integration/test_revision_lifecycle_e2e.py` |
| GitLab withholds protected credentials | canary `hostile`; `test_input_bundle.py` for prepare without a token |
| GitLab composition audit | `test_verify_pipeline_trust.py`, `test_gitlab_hostile_canary.py` |
| Symlinks in the snapshot | `test_input_bundle.py` |
| Artifact and configuration integrity | `test_consensus_integrity.py` |
| GitHub revision races and HTTP 406 | `test_input_bundle.py`, `test_github_platform.py`; too brief to reproduce live |
| Stale head | `test_post.py`; last live in the 4.0.0 canary |
| `refuted` | `integration/test_publish_e2e.py` on both fakes; last live in the 4.0.0 canary |
| Too little support (FYI), and findings that cannot be posted inline | `integration/test_publish_e2e.py`, `test_post.py` |
| A finding keeps its identity when lines move | `integration/test_revision_lifecycle_e2e.py`, `test_anchors.py` |
