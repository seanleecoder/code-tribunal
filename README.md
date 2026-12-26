# Code Tribunal

[![CI](https://github.com/seanleecoder/code-tribunal/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![Container Registry](https://img.shields.io/badge/GHCR-ai--review--reviewer-blue.svg)](.github/workflows/publish-ai-review-images.yml)

Code Tribunal is a multi-model code-review pipeline for GitLab merge requests
and GitHub pull requests. Independent reviewers propose structured findings;
deterministic code groups them, surfaces the ones two reviewers support
independently, maintains finding identity across revisions, and posts review
threads. Findings are informational: severity is an impact label, and the
pipeline reports whether review publication succeeded.

> **LLMs propose. Deterministic code decides.**

See an [example review](docs/reading-a-review.md#example).

The supported distribution is the digest-pinned OCI images together with the
GitLab CI template and GitHub reusable workflow in this repository. The Python
source is internal container implementation, not a supported Python package or API.

## What is supported

- GitLab merge-request pipelines through a direct protected include.
- GitHub reusable pull-request workflows for same-repository branches.
  External-fork reviews are skipped because provider secrets are deliberately withheld.
- Claude, Codex, and OpenCode reviewers through the shipped adapters. All are peer
  seats, and a panel needs all three.
- Deterministic consensus, persistent finding state, inline and summary
  posting, and human disposition commands.

## Where your code goes

Reviews send your diff, and any repository file a reviewer opens, to
[OpenRouter](https://openrouter.ai) and on to the model providers. You need an
OpenRouter account, and its terms and the providers' terms apply. Read
[data flow](docs/SECURITY_MODEL.md#data-flow) before using Code Tribunal on
private code.

## Important limitations

- Repositories containing symlinks are rejected during snapshot preparation,
  except symlinks named like reviewer agent files, which are left out.
- Container/runner network egress is not enforced. Adapter endpoint validation
  reduces exposure but does not constrain a compromised reviewer CLI.
- Model output is untrusted and may be wrong. Requiring two independent
  supporters reduces single-model error; it does not make findings
  authoritative. A posted thread means the concern is worth attention, not that
  a change is required.
- Code Tribunal does not decide whether a change may merge. A repository may
  independently require conversation resolution or successful CI; that is
  repository policy, not review policy.
- The trusted image pin is **not enforced inside the pipeline**: a consumer CI
  config can substitute the reviewer images. Containment relies on protected
  credentials being withheld from untrusted refs and on running
  `scripts/pipeline_trust.py` against your consumer config.
- A release is a signed tag whose templates pin both images by digest; its
  release body records the Candidate Canary run that tested those digests. See the
  [release process](docs/development/release-process.md) before making a maturity
  or security claim.

## Five-minute start

Choose the platform guide:

- [Install on GitHub](docs/getting-started/github.md)
- [Install on GitLab](docs/getting-started/gitlab.md)

Both guides cover prerequisites, least-privilege credentials, immutable pins,
the first run, verification, rollback, and uninstall.

## Local demonstration

The deterministic local path uses Python 3.15 and the development dependencies,
but no provider or platform credentials:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
make consensus-local LOCAL_OUT=/tmp/code-tribunal-demo
```

The command builds an input bundle from fixtures, runs one mock reviewer, computes
consensus, and validates the result against the shipped schema. Output is written
below `LOCAL_OUT`.

The demo runs one of the three review seats and no critics, so this output is
expected:

- `Review health: re-run recommended`, with five jobs reported as "no outcome
  delivered". They were never started.
- One finding with the decision `fyi`, because no second reviewer supported it.

The demo succeeded if `make` exits without an error.

For contributor setup and all quality checks, see
[development setup](docs/development/setup.md).

## Documentation

| Goal | Document |
|---|---|
| Understand a review of your change | [Reading a review](docs/reading-a-review.md) |
| Install on GitHub | [GitHub getting started](docs/getting-started/github.md) |
| Install on GitLab | [GitLab getting started](docs/getting-started/gitlab.md) |
| Configure reviewers and policy | [Configuration reference](docs/configuration.md) |
| Upgrade, observe, roll back, or respond to incidents | [Operations](docs/operations.md) |
| Diagnose a failed or quiet run | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Understand trust boundaries and residual risks | [Security model](docs/SECURITY_MODEL.md) and [security policy](SECURITY.md) |
| Inspect CLI, artifact, and platform contracts | [Reference index](docs/reference/README.md) |
| Contribute or understand the implementation | [Development index](docs/development/README.md) |

## Pipeline at a glance

One logical DAG performs five operations:

1. `prepare` binds the diff, repository snapshot, state, configuration, and
   revision metadata into an input bundle.
2. `review` runs enabled reviewers independently and validates their findings.
3. `critique` asks reviewers to assess anonymized peer findings.
4. `consensus` validates cross-stage integrity, groups findings, and surfaces
   each group two reviewer identities support independently.
5. `post` reconciles prior state and upserts GitLab discussions or GitHub review
   comments. It is the terminal stage: its exit status reports whether
   publication succeeded, never what the review found.

See [architecture](docs/development/architecture.md),
[consensus](docs/reference/consensus.md), and
[failure behavior](docs/operations.md#failure-behavior) for the full contract.

## Security reporting

Do not disclose credentials or sensitive model content in a public issue. Follow
the private reporting process in [SECURITY.md](SECURITY.md).

## License

Code Tribunal is licensed under the terms in [LICENSE](LICENSE). That licence does
not cover the third-party CLIs in the reviewer image. Claude Code is proprietary and
subject to Anthropic's terms; Codex, OpenCode and ripgrep are open source under their
own licences. See the [third-party notices](ai-review/images/licenses/THIRD_PARTY_NOTICES.md).
