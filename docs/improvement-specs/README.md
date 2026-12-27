# Improvement work and decisions

Check this page before you propose work. It lists what is open, and what was rejected, deferred or
deliberately kept. It does not describe the product: code, schemas, tests and templates win over it.

Finished specs are deleted; `git log` and the [changelog](../../CHANGELOG.md) hold them. The full
simplification audit of October 2026 is in
[git history](https://github.com/seanleecoder/code-tribunal/tree/ef8a13b/docs/improvement-specs/simplification-audit).

Last reviewed against `main` at `a329ac2` on 2026-12-24.

## Open

There are no open specs.

**Follow-up:** Renovate's first grouped pull request is due early on Monday 2026-12-28 (UTC). Confirm
that it groups updates as [decided](#releases-and-tooling).

Items left from the audit. Each needs its own decision before work starts, and a new product dimension
needs an ADR first:

| ID | Item | Status | Next step |
|---|---|---|---|
| S08 | One explicit output decoder per reviewer | Partial. The Claude and OpenCode text fallbacks and the handling of JSON inside strings stay | Delete one only if captured output of the current pinned CLIs proves it unused, in its own review. Keep rejecting duplicate keys and ambiguous answers. The stored OpenCode answers are not a complete set |
| S13 | Stop resolving threads because a finding is absent | Kept for now (2026-10-13) | Look again with data on how often runs are degraded. Consider "resolve only after a `full` run" **instead of** the resolution quorum, not on top of it |
| S18 | Prune tests by the contract they protect | Partial | Only together with a change to that contract |
| S19 | Fewer policies and documents, no speculative growth | Partial | Together with each change. No product expansion is authorized |
| X01 | Group findings once, before critique | Not started | Optional experiment, not on the roadmap |

## Deferred

Each needs a new decision before work starts.

| Item | Why it waits | Look again when |
|---|---|---|
| Use the CLIs' own review commands | Wanted later, not now | The maintainer takes it up |
| Drop reply commands, automatic resolution and the GitHub resolve token | GitLab users may rely on them | Users say they do not. Remove all three together: automatic resolution uses the token too |
| Remove the state ledger | Risks duplicate threads | The item above has shipped |
| Structured output only, for Codex | No data yet | Run-health data exists |
| Unanchored advisories (SPEC-46), review-scope exclusions (SPEC-48) | Nobody needs them | An adopter does |

**Keep native review possible:** keep launch arguments and output decoder separate for each seat, keep
Git in the reviewer image, and let the image-gate harness accept a Git checkout. The known obstacle is
that `codex exec review` needs a Git base, but the Codex seat has no shell and reads a copy. A shell
would put the OpenRouter key and the source within reach of a malicious pull request. Start with a small
Codex experiment. How Claude and OpenCode behave is unverified.

Other paused ideas are not on the roadmap: adaptive panel, standalone reducer, spend enforcement and
issue-tracker integration. See
[the plans at v4.0.0](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/archive/improvement-plans/README.md).

## Do not cut

- **The critique round.** In 9 sampled runs, 6 of 10 surfaced findings needed a critic's agreement. The
  sample is small and mostly demo changes.
- **The two-supporter rule.** It is the product.
- The separation between models and platform write tokens.
- Pinned digests and signed tags.
- Output escaping, secret redaction, symlink containment, and schema checks on model output and state.

## Decisions

### Reviewers and models

| Decision | Reason |
|---|---|
| Keep the agent CLIs for review and critique (2026-12-24) | Different harnesses see a change differently. Direct OpenRouter calls are rejected; simplify what surrounds the CLIs |
| Cursor is removed and its seat retired (2026-12-24) | The CLI is proprietary, without a confirmed licence to redistribute it ([ADR-0003](../decisions/0003-product-invariants-and-complexity-envelope.md#amendment-2026-12-24-cursor-seat-retired)) |
| Do not wait for a replacement (2026-12-24) | [PR #358](https://github.com/seanleecoder/code-tribunal/pull/358) is undecided, and a fourth reviewer needs its own ADR |
| Reject a review if every repository call failed, had no result or gave an unknown error (2026-11-26) | Unknown errors must not pass. The image gates catch changed wording |
| Reject every nonzero exit, even with a valid answer (2026-11-26) | Claude's fallback to an earlier answer applies only at exit 0 |
| Keep timeouts, effort and finding limits as settings (2026-12-24) | Simplification covers internal tooling only |
| Rejected: structured output only for every seat (2026-10-14) | Needs an ADR |
| Rejected: one prompt for review and critique (2026-10-14) | The two tasks have different inputs, tools and answer formats |
| Rejected: no effort setting per seat (2026-10-14) | The right effort depends on the model |
| Claude keeps stream-json (2026-11-27) | It carries the repository-tool health and the canary's proof of a read |
| OpenCode keeps text answers (2026-11-27) | Its v2 CLI cannot enforce a schema while generating |
| No further rewrite of the shell launchers (2026-11-01) | They only check prerequisites and start the CLI |

### Findings, threads and state

| Decision | Reason |
|---|---|
| Reopen a thread when its finding returns after a review confirmed it absent (2026-12-26) | Also if a person had used the resolve button before that review, so `post` need not look up who resolved it. While the finding is still reported, the button is respected |
| Do not publish a failed panel (2026-10-16) | The checks are already red, and the consensus log shows the health |
| Health stores only the grade and job rows (2026-10-16) | The renderer derives the advice |
| No record of tokens or cost (2026-10-16) | OpenRouter shows spending per key |
| State overflow: fix the cause; do not shed records to make the rest fit (2026-10-16) | The SPEC-52 draft for shedding is not adopted |
| `source=` in a thread marker stays optional forever (2026-10-19) | Not written since 3.0.0, but old threads keep it |
| Critique provenance (SPEC-45) is retired (2026-10-16) | Only `Found by` in the summary remains |
| Rejected: state only in threads (2026-10-14) | Needs an ADR, and FYI findings would lose their identity |

**Publication is not atomic, on purpose** (2026-11-16). CI locks, or equal locking by a custom caller,
protect live writers. A rerun on the same commit is supported, and a lost first ledger needs a manual
[repair](../operations.md#missing-ledger-repair). Writing an empty ledger first would not help. Look again
only for an observed need, with a separate design for state and rollback.

One exception (2026-12-27): `post` corrects an automatically resolved record if the thread list it already
reads shows the thread open, and lists a finding in the summary if its thread is missing. This adds no
pending state, request or schema change.

### Platforms and configuration

| Decision | Reason |
|---|---|
| Keep GitLab, both images and the job layout (2026-12-24) | GitLab is needed. One image with three jobs made sense only without the agent CLIs |
| No review policy in the reviewed repository (SPEC-47, 2026-10-13) | Nobody needs it. Variables or a custom image already cover it |
| No marker for changed image pins (SPEC-43, 2026-10-13) | A hostile CI author can remove the check. Look again only after an incident that the audit script would have missed |

### Releases and tooling

| Decision | Reason |
|---|---|
| One grouped Renovate pull request a week, on Monday (2026-12-23) | Major versions get their own, and known vulnerabilities in direct npm and Python dependencies are fixed at once. One bad update blocks its group |
| No minimum age for a dependency release (2026-10-19) | Updates take the latest release, also in manual `.pin` files |
| The canary keeps a panel and a thread lifecycle on both platforms (2026-12-24) | Fakes cannot prove token scopes, GraphQL thread resolution or registry pulls. Drop a live step only if a test covers it and the live platform adds nothing |
| Rejected: one canary for both platforms (2026-10-14) | A pass on one platform does not prove the other |
| The canary fails if a seat does not read the fixture (2026-11-26) | Ordinary reviews without tool calls stay valid |
| `hostile` stays a checklist item (2026-11-27) | Publication enforces only `panel` and `lifecycle`. A change needs an amendment of ADR-0004 |
| 3.0.0 shipped without a live fork test on GitHub (2026-11-01) | No separate authorized namespace was available for a fork. It is a [coverage gap](../evidence/RUNBOOK.md#carried-coverage-gaps), not a waiver |
| Self-review stays manual (2026-12-24) | It does not prove live platform behavior; the canary must |
| The image gates share plumbing but keep every case (2026-12-24) | The cases catch CLI updates that change tools or output. Test drivers must not ship |
| Keep the Termux Ruff installer, `scan_evidence_leaks.py` and `post_result.schema.json` (2026-12-24) | Development happens on Termux, the [runbook](../evidence/RUNBOOK.md#leak-audit) uses the scanner, and the canary checks the schema |
| Old release notes, plans and finished runs are deleted from `main` (2026-12) | Git history and `v4.0.0` hold them ([ADR-0004](../decisions/0004-simplified-release-process.md) decision 5) |
| ADR-0002 and ADR-0004 are condensed (2026-12-27) | Most of ADR-0002 is no longer in force, and the migration in ADR-0004 is finished. Both link to their full text at `v5.0.0`. This replaces the decision of 2026-11-15 to leave the text of ADR-0002 unchanged |

## Standing obligations

- Keep these tests green: golden consensus, publishing and revision lifecycle end to end, and import
  boundaries.
- Update the coverage gaps in each release, as the
  [checklist](../development/release-process.md#release-pull-request-checklist) requires.
- **Order of findings (S10)** is stable for normal output. A hand-made artifact that uses one source ID in
  several path or category groups may order ties differently.
