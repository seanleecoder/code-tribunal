# CLI modules and exit codes

The templates call these Python modules inside the containers. Their command-line
behavior is a product contract; their Python functions are not a public API. Invalid
arguments exit 2.

| Command | Purpose | Failure |
|---|---|---|
| `python -m ai_review.input_bundle prepare --config PATH --out DIR` | Build the input bundle for a change | 1 |
| `python -m ai_review.input_bundle local --config PATH --diff PATH --repo PATH --out DIR` | Build a bundle from local fixtures | 1 |
| `python -m ai_review.adapter_runner REVIEWER STAGE` | Run and validate one review or critique | 1, with a failed outcome file if the manifest binding is valid, otherwise a short diagnostic |
| `python -m ai_review.consensus --inputs DIR --out PATH` | Reduce the evidence; `--findings-dir` and `--critiques-dir` are optional | 3 for no usable panel, or an artifact or configuration integrity failure |
| `python -m ai_review.post --inputs DIR --consensus PATH --out PATH` | Publish threads, summary and state; `--dry-run` is optional | 1; see [post](#post) |
| `python -m ai_review.schema validate --schema NAME --input PATH` | Validate one JSON artifact | 1 |
| `python -m ai_review.mock_reviewer REVIEWER STAGE` | Print a deterministic mock review or critique | nonzero |

Repository scripts, not shipped in the images:

| Command | Purpose | Failure |
|---|---|---|
| `python scripts/pipeline_trust.py PATH --template-project PROJECT --template-sha SHA` | Audit a GitLab consumer's CI composition | 1 for a trust violation, 2 for malformed input |
| `python scripts/check_markdown_links.py` | Check Markdown links and anchors offline | 1 |
| `python scripts/check_supply_chain_pins.py` | Check Dockerfile, template and lockfile pins | 1 |
| `python scripts/check_workflow_pins.py` | Run zizmor's pin audits on the workflows | 1, also if zizmor is missing |

Rely only on these codes, and read the structured artifact where there is one. Signals
and interpreter failures can produce others.

## Post

The exit code of `post` reports publication, never findings: a `blocker` still exits 0.
`--dry-run` uses the same codes.

| `post_result.status` | Exit |
|---|---:|
| `success` | 0 |
| `stale_head`: a newer revision replaced the run, so nothing was changed | 0 |
| `failed`, `partial_failed`, `state_overflow`, or any unknown status | 1 |
| None, because of a platform, configuration or artifact error | 1 |

## Common commands

```bash
make quality
make docs-check
make review-local REVIEWER=claude
make consensus-local
make validate-local
```

See [development setup](../development/setup.md) for what each one runs.
