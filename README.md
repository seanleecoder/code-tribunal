# Code Tribunal

[![CI](https://github.com/seanleecoder/code-tribunal/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![Container Registry](https://img.shields.io/badge/GHCR-ai--review--reviewer-blue.svg)](.github/workflows/publish-ai-review-images.yml)

Code Tribunal reviews GitLab merge requests and GitHub pull requests with three independent
AI reviewers: Claude, Codex and OpenCode. Each reviews the change and then judges the
others' findings. Fixed rules, not a model, post a thread when at least two reviewers support
a finding, and follow it as the change evolves.

> **LLMs propose. Deterministic code decides.**

See an [example review](docs/reading-a-review.md#example).

## Before you start

- **Your code leaves your platform.** Reviews send the diff, and any file a reviewer opens, to
  [OpenRouter](https://openrouter.ai) and the model providers, under their terms. You need an
  OpenRouter account. Read [data flow](docs/SECURITY_MODEL.md#data-flow) before you use it on private code.
- **Findings can be wrong.** A thread means that a concern is worth checking. Code Tribunal
  never decides whether a change may merge.
- **GitHub pull requests from external forks are skipped,** because they must not get your
  provider credentials.
- **Repositories with symlinks are rejected,** except for symlinked agent files such as
  `CLAUDE.md`, which are left out.
- **Two limits need your attention:** the reviewers' network access is not restricted, and
  anyone who can edit your CI configuration can replace the images. See the
  [security model](docs/SECURITY_MODEL.md#current-mitigations-and-residual-risks).

## Install

- [Install on GitHub](docs/getting-started/github.md)
- [Install on GitLab](docs/getting-started/gitlab.md)

You install a signed release: a workflow or template that pins both container images by
digest. The Python code is internal, not a package or API.

## Try it locally

This needs Python 3.15 and no credentials:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
make consensus-local LOCAL_OUT=/tmp/code-tribunal-demo
```

It runs one mock reviewer on a sample change and writes the result below `LOCAL_OUT`. It
succeeded if `make` exits without an error. Because only one of six jobs runs, expect
`Review health: re-run recommended` and one finding with the decision `fyi`.

## Documentation

| Goal | Document |
|---|---|
| Understand a review of your change | [Reading a review](docs/reading-a-review.md) |
| Choose models and settings | [Configuration](docs/configuration.md) |
| Upgrade, roll back or handle an incident | [Operations](docs/operations.md) |
| Fix a failed or quiet run | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Judge the risks | [Security model](docs/SECURITY_MODEL.md) |
| Look up commands, files and rules | [Reference](docs/reference/README.md) |
| Contribute | [Development](docs/development/README.md) |

Report security problems privately, as described in [SECURITY.md](SECURITY.md).

## License

Code Tribunal is licensed under the terms in [LICENSE](LICENSE). That licence does not cover
the third-party CLIs in the reviewer image. Claude Code is proprietary and subject to
Anthropic's terms; Codex, OpenCode and ripgrep are open source under their own licences. See
the [third-party notices](ai-review/images/licenses/THIRD_PARTY_NOTICES.md).
