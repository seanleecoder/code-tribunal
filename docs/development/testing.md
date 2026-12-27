# Testing strategy

| Folder | Protects |
|---|---|
| `unit/` | Parsing, configuration, adapters, consensus, posting, workflows, release tools |
| `contract/` | Both platforms behaving alike, and golden consensus cases |
| `integration/` | Prepare and publish on fake platforms, and threads across revisions |
| `security/` | Hostile model text and authentic state |

- When behavior changes, update the smallest relevant test and any golden file.
- Run `make update-golden` only when you mean to change the reducer's contract, and review the
  diff.
- Test everything that writes or admits an artifact against the shipped JSON schemas, with real
  artifacts.
- People review documented defaults, schema versions and job names against their
  [authorities](../decisions/0003-product-invariants-and-complexity-envelope.md#sources-of-truth).
  `make docs-check` checks only links.

CI runs `make quality`; see [setup](setup.md). Fakes cannot prove protected variables, token
scopes, required checks or registry pulls. The
[Candidate Canary](release-process.md) tests those live before each release.

## Image gates

`scripts/smoke_image.sh SUITE IMAGE` tests a built image without network access. The image
workflow runs all five suites on every image build, before the images are handed on.

| Suite | Proves | Cases |
|---|---|---|
| `base` | Imports, stage commands and shipped files work on a read-only root | [`smoke_packaged.py`](../../scripts/smoke_packaged.py) |
| `reviewer` | The same, plus licences, CLI packages and a mock review, critique and consensus | [`smoke_packaged.py`](../../scripts/smoke_packaged.py) |
| `claude` | Repository tools work, and a critique gets none | [`smoke_claude.py`](../../scripts/smoke_claude.py) |
| `codex` | The same, plus no shell, no writes and a pinned tool list | [`smoke_codex.py`](../../scripts/smoke_codex.py) |
| `opencode` | Batches, every effort level, permissions, no credentials in tools, pinned `rg` | [`smoke_opencode.py`](../../scripts/smoke_opencode.py) |

The three CLI suites run the real CLI and the shipped launcher against a scripted provider in the
same container. No credential is used. Each suite uses two containers: `stock`, and `faults`,
where root cannot bypass file permissions, so an unreadable file really fails. They all prove that:

- an answer does not count if every repository call failed, even if it is valid;
- a missing file or an empty search is a normal result;
- a later successful call makes the run usable again;
- files outside the snapshot cannot be read.

When a CLI changes, add or change a case; never weaken one. A failed gate, or one that did not
run, blocks the merge and the release. A fake CLI, an invented model ID, `--version` or a Termux
run is no substitute. The logs contain the output needed for new
[fixtures](../../ai-review/tests/fixtures/claude/README.md).

OpenCode reports a broken `rg` as an empty search, which no health rule can detect. The
`rg-execution` case is the proof that the pinned `rg` runs.

### Codex image gate

The Codex suite uses two real model IDs, `openai/gpt-6.1-sol` and the configured default, because
model metadata decides which tools Codex offers. It fails if:

- the tool list changes, or `ALL_TOOLS` does not name the repository tools;
- `apply_patch` is not refused by the read-only sandbox itself;
- Codex words its reconnect notice differently. That notice is the only top-level error the
  decoder accepts.

## Real models

A scripted provider already knows the tool names. That a real model finds them is shown by a
[paid check](https://github.com/seanleecoder/code-tribunal/actions/runs/44086897649) of the
default Codex model and, for each release, by the canary's panel campaign: all three reviewers
must read a helper file that the change does not touch. Only a successful tool result with content
from that file counts; see
[`canary_repo_read.py`](../../ai-review/src/ai_review/canary_repo_read.py).
