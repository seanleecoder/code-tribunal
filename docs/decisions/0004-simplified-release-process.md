# ADR-0004 — Simplified release process and installation direction

- **Status:** Accepted on 2026-10-18. Decision 2 amended on 2026-12-24, decision 5 on 2026-12-23, and
  decision 9 on 2026-10-18, 2026-12-12 and 2026-12-23.
- **Date:** 2026-10-14
- **Decision:** Simplification audit S01, N01 (supply-chain pins) and N03 (GitHub installation)
- **Amends:** the release authority in [ADR-0003](0003-product-invariants-and-complexity-envelope.md), and the
  supply-chain consequence of [ADR-0001](0001-container-template-distribution.md)
- **Effective:** from 2.1.0. Every 2.0.x release used the old process.
- **Full text:** condensed on 2026-12-27, with the amendments worked in. The original, with the finished
  migration plan, is
  [this record at v5.0.0](https://github.com/seanleecoder/code-tribunal/blob/v5.0.0/docs/decisions/0004-simplified-release-process.md).

## Context

The old process had its own state machine: input files, waivers, generated evidence records, a signed
manifest and frozen notes. The 2.0.1 and 2.0.2 releases needed many fixes to that tooling, and none changed
what users run. The assurance that matters already existed elsewhere: image digests in the templates, build
attestations, the Candidate Canary and the signed tag.

## Decision

### 1. Release authority

A release is the SSH-signed tag `vX.Y.Z` on a release commit `P`. The image digests in `P`'s templates are its
identity. The release notes record it with the canary's verdict. Input files, waivers, evidence records, the
manifest and its checksum are retired.

### 2. Assurance: the core canary on every release, without waivers

- Every release needs a green `panel` and `lifecycle` on the exact pinned digests. Publication enforces it.
  Releases are rare, so one rule costs less than the machinery for exceptions.
- `hostile` is required only if a release changes the GitLab template, `pipeline_trust.py`, or how prepare gets
  credentials. Most of what it checks is the demo's own protection. The release review confirms it.
- Each campaign keeps only steps that need a live platform (2026-12-24); tests cover the rest. See the
  [step list](../evidence/RUNBOOK.md#candidate-canary).
- The body-format refresh, effort routes and three-seat smoke run are checklist items, only when relevant.
- A known gap is described in the release's known limitations, never recorded as a waiver.
- Scheduled canaries and canaries for each pull request are out of scope.

### 3. Authorization

Every tag is verified against `allowed_signers` on `main`. Publication runs code from `main`, never from the tag.
It has no environment gate, because users can verify the signed tag themselves.

### 4. Release commit

- `R` is the source commit of the images. `P` only pins them, and is merged with a merge commit.
- `check_release.py pins` checks that all jobs use one base and one reviewer image, that
  `AI_REVIEW_TRUSTED_IMAGE_SHA` equals `R`, that `R` is an ancestor of `P`, and that `R..P` changes only the reusable
  GitHub workflow, the GitLab template, `CHANGELOG.md` and `docs/`.
- The check looks only at paths. The release review reads the changes.

### 5. Assets and notes

- Releases have no assets. The notes are the changelog section and a generated identity block. They are the lasting
  record, because the canary's files expire.
- The old `release/<version>.md` notes were deleted from `main` (2026-12-23). Each stays at its own tag.

### 6. Provenance claim

Provenance means GitHub build attestations and a canary on the exact digests. The guarantees of the 2.0.x certificate
and manifest end with 2.0.x. Old tags, releases and assets stay as they are.

### 7. Publication

- The version's suffix decides whether a release is a prerelease. A release becomes the latest, unless a backport sets
  `latest=false`.
- Retries are started from `main`, for `v3.0.0` and later only.
- `IMAGE_VERSION` in the publish workflow is the only source of the image tag series.

### 8. Canary

The canary is a workflow on protected `main` behind an environment gate, with one module per platform. Its lifecycle
must stay deterministic, using the runner's mock switch.

### 9. Supply-chain pins (N01)

- **Updates:** Renovate, as the hosted app, updates npm, Python, Dockerfile and action pins.
- **Lychee** keeps its verified installer and the only manual pin, `lychee.pin` (2026-10-18). Its GitHub action
  downloads a file without checking it, and Renovate cannot recompute the SHA-256.
- **Workflow pins:** zizmor checks `unpinned-uses`, `unpinned-images` and `ref-version-mismatch`. It reads only GitHub
  workflows, and Renovate does not reject an unpinned reference.
- **So these checks stay in the repository:** every `FROM` uses a digest, the reviewer's default base image equals the
  base `FROM`, both platforms pin the same images, and the Dockerfiles use `npm ci` and pip's `--constraint`. An external
  linter may replace them only if it rejects every mutable `FROM` and `ARG` default.
- **ripgrep** comes from the Codex package, for Codex and OpenCode (2026-12-12). A Codex update can therefore change
  search for both; the image gates test it.
- **Cursor's** pin was deleted with its CLI (2026-12-23).

### 10. GitHub installation direction (N03)

Users call one reusable workflow at a release commit, instead of copying a template. Released in 3.0.0 on 2026-11-01 as
a breaking change. This repository's caller uses the workflow of the same commit, and changes to the caller belong in
`R`. The [3.0 acceptance](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/docs/evidence/CONSUMER-PROJECTS.md#exact-pair-30-cutover-acceptance)
records calls from another repository. A live test with a fork is still a
[coverage gap](../evidence/RUNBOOK.md#carried-coverage-gaps).

### Sources of truth

| Concern | Authority |
|---|---|
| Released identity | The [GitHub reusable workflow](../../.github/workflows/ai-review-reusable.yml) and [GitLab template](../../ai-review/ci/review.gitlab-ci.yml) at the signed release tag |
| Release assurance | The canary run cited in the release notes, verified at publication |
| Release notes | The `CHANGELOG.md` section for the version |

## Consequences

- About 9,000 lines of scripts, tests, evidence documents and workflows were removed.
- The audit trail is thinner but sufficient: signed tag, pinned digests, attestations and the canary's verdict.
- The release review must read `R..P`, which a script did before.
- Anyone who downloaded the manifest lost it from 2.1.0 on.
- Another release authority still needs a new ADR.

## Rollback

Restore the old scripts and input file from git history. Releases made under this record stay valid, because their
identity is the signed tag and its digests.
