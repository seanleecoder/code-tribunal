# Improvement specifications and status

Requirement documents for work that is proposed, in progress, paused, or
superseded. They are not current product documentation: where a spec conflicts
with code, schemas, tests, canonical templates, or the task-oriented docs, the
executable contract wins.

**Completed specifications are not kept here.** Any spec absent from this page
is implemented, superseded, or obsolete. Its requirement document was deleted
rather than archived. `git log` holds them, and a completed spec describes work
already visible in the code, tests, and [`CHANGELOG.md`](../../CHANGELOG.md).
Read those for current behavior.

Last reviewed against main at `a329ac2` on 2026-12-24. Decisions about shipped
work were pruned from this page on 2026-11-15; the previous revision in git
history holds the full 2026-10-13 to 2026-10-26 log and the completed release
sequence.

## Open specifications

None.

## Open follow-ups

- Renovate's first grouped pull request is due early on Monday 2026-12-28 (UTC).
  Confirm that it groups updates as [intended](#simplification-decisions-2026-12).

## Simplification work

The [simplification audit](simplification-audit/README.md) lists the items that
remain open: S08 (partial), S13 (kept for now), S18 and S19 (continuing with
each owning change), and X01 (not on the roadmap). Every other audit item is
done. The audit also records the rejected and deferred product calls.

The approved simplification work of December 2026 is finished. Its
[decisions](#simplification-decisions-2026-12) list what was kept, rejected and
deferred.

## Retired, rejected and paused

- **SPEC-45** (critique provenance) is retired (2026-10-16). Only `Found by` on
  summary entries survives. ADR-0002 decision 2 is amended accordingly.
- **SPEC-47 phases (ii)/(iii)** (repository-hosted review policy) are rejected
  (2026-10-13). No adopter needs them, and operator variables or a custom image
  already cover per-deployment policy.
- **SPEC-46** (unanchored advisories) and **SPEC-48** (review-scope exclusions)
  are archived until an adopter needs them.

Indefinitely paused ideas are kept in git history only, in
[`archive/improvement-plans` at v4.0.0](https://github.com/seanleecoder/code-tribunal/blob/v4.0.0/archive/improvement-plans/README.md): adaptive
panel, standalone reducer, spend enforcement, issue-tracker integration,
unanchored advisories and review-scope exclusions. They are not on the roadmap.

## Maintainer decisions that still apply

| Question | Decision | Consequence |
|---|---|---|
| S13 absence-based resolution (2026-10-13) | Keep for now | Revisit with run-health data. Consider "auto-resolve only on a full-grade run" as a replacement for the resolution quorum, not an addition (noted 2026-10-16). |
| SPEC-43 drift marker (2026-10-13) | Rejected | Documentation only. A hostile CI author can drop the marker check; reconsider only after a pin-drift incident the auditor would have missed. |
| Failed-panel publication (2026-10-16) | Not built | A failed panel already turns the checks red; consensus prints the health rendering to its job log instead. |
| Usage and cost capture (2026-10-16) | Not built | Spend is visible per key in OpenRouter. No Codex event sidecar. |
| Run-health record (2026-10-16) | Grade and job rows only | No stored action, reasons, notes or critique coverage. The renderer derives the action line. |
| State overflow (2026-10-16) | Fix the causes; do not shed | The SPEC-52 draft's shed ladder, backend-aware ceilings and shed provenance are not adopted. |
| Marker `source=` (2026-10-19) | Permanently optional in the marker grammar | No longer written since 3.0.0. Threads that are never refreshed keep it indefinitely, so the reader stays. |
| Dependency release age (2026-10-19) | No minimum release age | Updates take the latest release, including manual `.pin` refreshes. Since 2026-12-23 Renovate opens them [weekly](#simplification-decisions-2026-12), not as soon as they are released. |

## Post-3.1.1 decisions (2026-11-27)

| Question | Decision | Consequence |
|---|---|---|
| Enforce `hostile` at publication | Keep checklist-only | ADR-0004 decision 2 stands: `check_release.py` requires only `panel` and `lifecycle`, and the release review checks `hostile` when its trigger paths changed. Changing this needs an ADR-0004 amendment. |
| Deferred output-format calls | Close two as overtaken | Claude keeps stream-json and OpenCode stays text-answer; see the [simplification audit](simplification-audit/README.md). Structured-only Codex stays deferred. |

## Cursor image decision (2026-12-23)

| Question | Decision | Consequence |
|---|---|---|
| Cursor CLI in the public reviewer image | Remove it and retire the seat (2026-12-24) | The CLI is proprietary and has no confirmed redistribution licence. 4.0.0 removed the CLI and paused the seat; 5.0.0 retires the seat with its settings and credential ([ADR-0003](../decisions/0003-product-invariants-and-complexity-envelope.md#amendment-2026-12-24-cursor-seat-retired)). |
| Replacement | Do not wait for one (2026-12-24) | Replaces the earlier decision to wait for Grok Build. [PR #358](https://github.com/seanleecoder/code-tribunal/pull/358) is undecided, and any fourth reviewer needs its own ADR. |

## Simplification decisions (2026-12)

| Question | Decision | Consequence |
|---|---|---|
| Historical material on `main` | Delete | The `release/` notes, `archive/` plans, changelog before 3.0.0, finished runs in the consumer-projects page and the Cursor runtime probe are gone from `main`. Git history and `v4.0.0` hold them ([ADR-0004](../decisions/0004-simplified-release-process.md) decision 5). |
| Renovate cadence | One grouped pull request a week | Renovate groups updates on Monday mornings (UTC). Major updates get their own grouped pull request, and known vulnerabilities in direct npm and Python dependencies are fixed at once. One bad update blocks its group. |
| Agent CLIs (2026-12-24) | Keep them for reviews and critique | Different harnesses give different perspectives on a change. Replacing them with direct OpenRouter calls is rejected, so simplify what surrounds the harnesses. |
| Platforms and images (2026-12-24) | Keep GitLab, both container images and the current job layout | GitLab support is needed. Dropping the images, or merging them into one image and three jobs, only made sense without the agent CLIs. |
| Automatic self-review (2026-12-24) | Keep it manual | Self-review is no safety net for live platform behavior, so the canary must cover it. |
| Canary live checks (2026-12-24) | Keep a panel and a thread lifecycle on both platforms | Test fakes cannot prove token scope, GraphQL thread resolution or registry pulls. Drop another live step only when an ordinary test covers it and the live platform adds nothing. |
| CLI image gates (2026-12-24) | Share the plumbing; keep every case | The cases catch a CLI update that changes tool access or output. The test drivers must not ship in the image. |
| Developer tooling (2026-12-24) | Keep the Termux Ruff installer, `scan_evidence_leaks.py` and `post_result.schema.json` | Development happens on Termux, the [runbook](../evidence/RUNBOOK.md#leak-audit) uses the leak scanner, and the schema describes a versioned output artifact that the canary checks. |
| Returning findings (2026-12-26) | Reopen a thread once a review had confirmed the finding absent | This includes threads a person resolved with the platform's button before that review, so `post` does not look up who resolved a thread. While the finding is still reported, the button is respected. |
| User settings (2026-12-24) | Keep timeouts, effort and finding limits | Simplification covers internal tooling only. |

### Deferred

Each needs a new decision before work starts.

| Item | Why it waits | Look again when |
|---|---|---|
| Use the harnesses' native review commands | Wanted later, not now | The maintainer takes it up; the December 2026 work no longer blocks it |
| Drop reply commands, automatic resolution and the GitHub resolve token | GitLab users may rely on them | Users say they do not. Remove the three together, because automatic resolution also uses `AI_REVIEW_GITHUB_RESOLVE_TOKEN` |
| Remove the state ledger | Risks duplicate threads | The item above has shipped |

**Keep native review possible.** Keep each seat's launch arguments and output codec
separate, so that a seat can later return plain review text. Keep Git in the reviewer
image, and let the shared image-gate harness accept a Git checkout as well as a copied
snapshot.

Known obstacle: `codex exec review` compares against a Git base, while the Codex seat
has no shell and reads a copied snapshot. A shell would put the OpenRouter key and the
source within reach of a malicious pull request. Start with a small Codex experiment.
How the Claude and OpenCode commands behave in this setup is unverified.

### Do not cut

- The critique round. In 9 sampled runs, 6 of 10 surfaced findings needed a critic's
  agreement. The sample is small and mostly demo changes.
- The two-supporter rule. It is the product.
- The separation between models and platform write tokens.
- Pinned digests and signed tags.
- Output escaping, secret redaction, symlink containment, and schema checks on model
  output and saved state.

## Repository-tool health decisions (2026-11-26)

| Question | Decision | Consequence |
|---|---|---|
| Rejection threshold | Reject when every attempted repository call failed, had no result, or returned an unclassified error | This matches Codex's existing recovery rule. Unknown error shapes fail closed, and the image gates catch wording drift on CLI bumps. |
| Nonzero exit | Reject every seat's nonzero exit, even with valid stdout | Claude's preceding-answer fallback applies only at exit 0. |
| Canary witness | Blocking for Claude, Codex and OpenCode | A live model that skips the fixture read fails the panel campaign. Ordinary zero-tool reviews stay valid. |

## Maintainer scope decisions (2026-11-01)

- Retain absence-based resolution pending health evidence; no S13 policy change.
- Keep S08 fallback deletion dependent on current pinned-CLI traces, not S05 alone.
- Ship 3.0.0 with the live GitHub fork-skip check pending: no separate authorized
  namespace was available for a fork. It is a CHANGELOG known limitation and a
  [carried coverage gap](../evidence/RUNBOOK.md#carried-coverage-gaps), not a waiver;
  regression coverage still checks the guard.

## Documentation sweep decisions (2026-11-15)

| Question | Decision | Consequence |
|---|---|---|
| Simplification review text | Delete; keep only open rows | `SIMPLIFICATION_REVIEW.md` is deleted and the audit README lists S08, S13, S18, S19, X01 and the rejected or deferred calls. |
| This index | Keep live decisions only | Rows about shipped work and the completed release sequence are removed; git history holds them. |
| Legacy implementation spec and 1.0.0 walkthrough | Delete both | Neither describes the current product. The six paused plans stayed under `archive/` until 2026-12-23. |
| COMPAT-010 | Close now | 2.1.x publication retry has ended: `v2.1.0` is published and only the latest release is supported. The code path, its tests and the register row go in a separate release-tooling pull request. |
| 3.0 upgrade material | Consolidate in `operations.md` | One "Upgrades and rollbacks" section held it until COMPAT-009 closed after 3.1.1; it now points at the 3.1.1 documentation, and install guides link there. The configuration key migration stays in `configuration.md`, where runtime errors point. |
| Shipped-change narrative | Condense to the current contract | `architecture.md` and the artifacts reference state invariants without staging rationale or version deltas. |
| Compatibility target audit | Drop the dated section | The register table is the single source; the release checklist records why each row remains or was deleted. |
| Historical evidence redirect | Delete | `docs/history/evidence/README.md` served one link in the frozen `release/1.0.0.md`; frozen notes are not link-checked. |
| Demo consumers | Migrate before the next release | Done on 2026-11-15 at 3.1.0. The six open evidence change requests were closed rather than migrated, and GitLab pipeline variables were restricted. |
| COMPAT-009 window | Close one release after the demo migration | Closed after 3.1.1 shipped on 2026-11-27; the converter and its register row are deleted. |
| Retained decision rows | Keep the eight above | Each records a rejected or deliberately limited option that current docs do not otherwise explain. |
| ADR-0002 index row | State what is in force | Decision 1 in force, 2 withdrawn, 3 superseded, 4–5 unbuilt. The ADR text is unchanged. |

## Publication recovery decision (2026-11-16)

Keep the current publication protocol: canonical CI locks and equivalent custom
caller serialization cover live writers. Same-head retries remain supported;
lost first-ledger history after a push needs explicit repair. An initial empty
ledger does not make publication atomic. Revisit stronger recovery only for an
observed requirement and a separate state/rollback design.

One narrow exception (2026-12-27): `post` corrects an automatically resolved record when
the thread list it already reads shows that thread open, and lists a finding in the
summary when its saved thread is missing. It adds no pending state, platform request or
schema change, and publication is still not atomic.

## Standing obligations

- Keep the regression gates green: the golden consensus fixtures, the publish
  and revision-lifecycle end-to-end fixtures, and the import-boundary test that
  keeps the planning modules free of platform clients.
- Each release updates the carried coverage gaps through the release checklist's
  [Known limitations](../development/release-process.md#release-pull-request-checklist)
  item.
- For release work, follow the [release process](../development/release-process.md)
  and the [evidence runbook](../evidence/RUNBOOK.md).
