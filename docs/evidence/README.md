# Live evidence

Live evidence complements executable tests; it does not replace them. Whatever an
operator publishes from a live run (a release body, a CHANGELOG limitation, a change
request, a retained artifact) carries only sanitized identifiers, digests, outcomes
and audit results. Never publish credentials, CLI session material, private consumer
coordinates, proprietary source, or sensitive model content.

| Page | Contents |
|---|---|
| [`RUNBOOK.md`](RUNBOOK.md) | operator mechanics for live checks, manual diagnosis of canary campaigns, and the [carried coverage gaps](RUNBOOK.md#carried-coverage-gaps) |
| [`CONSUMER-PROJECTS.md`](CONSUMER-PROJECTS.md) | the public demo consumers the canary and manual checks use, and their per-release setup |

## Per-release evidence

From 2.1.0, a release is traced by its signed tag and the canary run its release
body cites, together with that run's verdicts; see the
[release process](../development/release-process.md).

Releases up to 2.0.3 used generated evidence records. Their notes and records stay
at each tag, for example
[`v2.0.3:release/`](https://github.com/seanleecoder/code-tribunal/tree/v2.0.3/release)
and [`v2.0.3:docs/evidence/`](https://github.com/seanleecoder/code-tribunal/tree/v2.0.3/docs/evidence).

## Live versus regression coverage

Live runs spend real tokens and platform quota, so they cover only what a test
cannot stand in for.

| Behavior | Proven by |
|---|---|
| Image identity, OCI revision labels, provenance | canary `verify-candidate` |
| Real review and critique on every seat, both platforms | canary `panel` |
| Posting and state lifecycle on the real platform APIs | canary `lifecycle` (mock reviewers); `test_post.py`, `integration/test_publish_e2e.py`, `integration/test_revision_lifecycle_e2e.py` |
| Protected-credential withholding on GitLab | canary `hostile`; prepare failing closed without a platform token in `test_input_bundle.py` |
| GitLab composition audit | `test_verify_pipeline_trust.py`, `test_gitlab_hostile_canary.py` |
| Snapshot symlink containment (SPEC-31) | `test_input_bundle.py` |
| Artifact and configuration integrity (SPEC-33) | `test_consensus_integrity.py` |
| GitHub revision races and the HTTP 406 path (SPEC-34) | `test_input_bundle.py`, `test_github_platform.py`; the windows are too narrow to reproduce live |
| Stale-head no-op | `test_post.py`; last driven live by the 4.0.0 canary |
| `refuted` disposition | `integration/test_publish_e2e.py` on both platform fakes; last driven live by the 4.0.0 canary |
| Below-quorum FYI and the inline-unmappable summary fallback | `integration/test_publish_e2e.py`, `test_post.py` |
| Finding identity across line movement | `integration/test_revision_lifecycle_e2e.py`, `test_anchors.py` |
