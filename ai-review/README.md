# AI review implementation

The container implementation and the CI templates. To use Code Tribunal, start with the main
[README](../README.md).

Supported artifacts:

- [`ci/review.gitlab-ci.yml`](ci/review.gitlab-ci.yml): GitLab template.
- [`ai-review-reusable.yml`](../.github/workflows/ai-review-reusable.yml): GitHub workflow.
- [`config/review.yaml`](config/review.yaml): default configuration.
- [`schemas/`](schemas/): JSON schemas of the artifacts.
- [`images/`](images/): files that build the two images.

Internal parts:

- [`src/ai_review/`](src/ai_review/): Python code. It has no public API.
- [`adapters/`](adapters/): shell scripts that start a reviewer CLI.
- [`prompts/`](prompts/) and [`rules/`](rules/): what the reviewers are told.
- [`tests/`](tests/): unit, contract, integration and security tests.

See [architecture](../docs/development/architecture.md) for how they fit together.
