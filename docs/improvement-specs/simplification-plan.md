# Simplification plan

A list of ways to shrink Code Tribunal, with the decision on each. It is written so
that any person or coding agent can pick up the work from here.

The maintainer decided every item below on 2026-12-24 except item 13. Work on items
marked *approved*. Do not start items marked *deferred* or *rejected* without a new
decision.

## Current state

Last updated: 2026-12-24.

- **Done:** items 1 and 2, in [PR #404](https://github.com/seanleecoder/code-tribunal/pull/404).
- **Done:** item 8, the Candidate Canary clean-up, in
  [PR #406](https://github.com/seanleecoder/code-tribunal/pull/406) and
  [PR #407](https://github.com/seanleecoder/code-tribunal/pull/407). Every campaign
  has passed live on the new workflow.
- **Done:** item 14, in
  [PR #409](https://github.com/seanleecoder/code-tribunal/pull/409).
- **Done:** item 10, in
  [PR #410](https://github.com/seanleecoder/code-tribunal/pull/410).
- **In progress:** item 5, on branch `retire-cursor`. It is the last approved item.
- **Check:** Renovate's first grouped pull request is due early on Monday
  2026-12-28 (UTC). Confirm that it groups updates as intended.

## How to continue

1. Read [AGENTS.md](../../AGENTS.md), this page and the ADR that the item changes.
2. Compare this page with `git log origin/main`, open pull requests and other
   worktrees. If they disagree, trust the repository and correct this page.
3. Take the first unfinished item in [Approved work](#approved-work). Set it to
   *in progress* with the branch name before starting.
4. Recheck its file list and line estimate. They date from 4.0.0.
5. In the pull request that finishes the item, set it to *done* with the pull
   request link, update [Current state](#current-state) and add a [log](#log) line.
6. When the approved work is done, move lasting decisions to the
   [index](README.md) and delete this page.

Statuses: *approved*, *in progress*, *blocked*, *done*, *deferred*, *rejected*.

## Guiding decision

The agent CLIs stay. Different harnesses give different perspectives on a change,
and their native review commands may be used later. So simplify what surrounds the
harnesses, not the harnesses themselves. Both platforms stay as well.

## Approved work

In working order. Item numbers are fixed; they do not show the order. Line counts
are rough estimates of deletions.

| Order | # | Item | Benefit | Risk | Release | Status |
|---|---|---|---|---|---|---|
| – | 1 | Delete historical material and the Cursor probe | about 4,000 lines | Very low | none | **done**, #404 |
| – | 2 | Group Renovate into weekly pull requests | Far fewer pull requests | Low: one bad update blocks its group | none | **done**, #404 |
| 1 | 8 | Merge duplicate canary code and trim steps | 1,500–2,500 lines, shorter releases | Low to medium: a dropped step may hide a platform bug | any | done |
| 2 | 14 | Share one test harness between the CLI image gates | 600–900 lines; a new harness gets cheaper to test | Low if every case is kept | any | done |
| 3 | 10 | Trim internal schemas and developer tooling | 700–1,000 lines | Low: no user-visible change | any | done |
| 4 | 5 | Retire the Cursor seat | about 450 lines, one credential | Low: 4.0.0 already rejects it | 5.0.0 | in progress |

Prune tests with the code they cover, not as a separate project (audit item S18).

### 8. Candidate Canary

Keep a real panel and a thread lifecycle on **both** platforms.

- Files: `scripts/canary.py`, `canary_github.py`, `canary_gitlab.py`,
  `canary_panel.py`, `candidate_canary_common.py`, `demo_preflight.py`,
  `candidate-canary.yml` and their tests.
- Start by listing each lifecycle step with the ordinary test that covers the same
  behavior. Drop a step only when a test covers it and the live platform adds nothing.
- Always keep live checks for token scope, GraphQL thread resolution and registry
  pulls. Test fakes cannot prove those. Self-review stays manual, so it is no
  safety net.
- Move code shared by the two platform drivers into the common module.
- Dropping a campaign, or changing what a release requires, amends ADR-0004.
- **Part 1, live steps:** `lifecycle` goes from 11 review runs to 5 on GitHub and
  from 9 to 5 on GitLab. See the ADR-0004 decision 2 amendment.
- **Part 2, code:** one workflow job, one `create`, `run`, `cleanup` path and one
  summary format for every campaign. `check_release.py` reads that format, so it
  rejects canary runs made before part 2.
- Prove the result with a full canary run before a release depends on it. The
  `panel` campaign spends model tokens and needs the maintainer's approval.

### 14. Shared harness for the image gates

Each CLI gate had its own stub provider, case runner, fault setup and wrapper.
`smoke_harness.py` and `smoke_image.sh` now hold that plumbing, and each
`smoke_<cli>.py` keeps its provider protocol and cases. **Every case is kept**: these
gates catch a CLI update that changes tool access or output. The drivers must still
not ship in the image.

### 10. Internal schemas and developer tooling

- **Image checks:** `scripts/smoke_packaged.py` replaces the `ai_review_smoke` package
  that shipped in the images. It is mounted like the CLI gates, so no test code or
  fixture ships. Dropped checks are ones that the image build, a CLI gate or the
  checkout suite already makes.
- **Schemas:** `pooled_findings.schema.json` is gone. Only the runner wrote and used
  that audit file. `post_result.schema.json` **stays**: it describes a versioned output
  artifact, and the canary checks live runs against it.
- **`check_dev_tools.py`:** still blocks on the executed version, without the report of
  where the tool was loaded from.
- **Kept:** the Termux Ruff installer, because development happens on Termux;
  `scan_evidence_leaks.py`, because the
  [runbook](../evidence/RUNBOOK.md#leak-audit) uses it; and COMPAT-014, because the
  closed demo pull requests that hold a v1 ledger are not converted or retired.
- Do **not** remove user settings such as timeouts, effort or finding limits.
- Do not switch to `lycheeverse/lychee-action`; ADR-0004 decision 9 records why.

### 5. Cursor seat

Replaces the 2026-12-23 decision to wait for Grok Build. Merge it only when the next
release may be 5.0.0. The maintainer confirmed that on 2026-12-24, and the item opens
the 5.0 image series.

- Remove the registry entry and `paused` field, `adapters/cursor.sh`, the config and
  template plumbing, `CURSOR_API_KEY`, and the separate `GITLAB_ISOLATION_SECRETS`
  list.
- Keep `test_temporary_compatibility.py`: it guards the whole register.
- Amend ADR-0003 and close COMPAT-015.
- [PR #358](https://github.com/seanleecoder/code-tribunal/pull/358) proposes Grok as
  Cursor's replacement. Its future is still open. After this item, Grok would be a
  new seat and need its own ADR.

## Deferred

| # | Item | Why | Look again when |
|---|---|---|---|
| 15 | Use the harnesses' native review commands | Wanted later, not now | The approved work is done |
| 9 | Drop reply commands, automatic resolution and the GitHub resolve token | GitLab users may rely on them | Users say they do not |
| 11 | Remove the state ledger | Depends on item 9; risks duplicate threads | Item 9 has shipped |

**Keep item 15 possible.** In the approved work:

- keep each seat's launch arguments and output codec separate, so that a seat can
  later return plain review text;
- keep Git in the reviewer image;
- let the shared image-gate harness accept a Git checkout, not only a copied
  snapshot.

Known obstacle: `codex exec review` compares against a Git base, while the Codex seat
has no shell and reads a copied snapshot. A shell would put the OpenRouter key and
the source within reach of a malicious pull request. Start with a small Codex
experiment. How the Claude and OpenCode commands behave in this setup is unverified.

If item 9 is taken up, remove its three parts together: automatic resolution uses
`AI_REVIEW_GITHUB_RESOLVE_TOKEN` too.

## Rejected

| # | Item | Why |
|---|---|---|
| 3 | Turn automatic self-review back on | It stays manual |
| 4 | Replace the agent CLIs with direct OpenRouter calls, for reviews or for critique | Harness diversity is part of the product |
| 6 | One image and three jobs | Only made sense with item 4 |
| 7 | Drop GitLab | GitLab support is needed |
| 12 | Drop container images | Needed items 4 and 7 |

Item 13, freezing or archiving the project, was listed as an option and not chosen.

## Do not cut

- The critique round. In 9 sampled runs, 6 of 10 surfaced findings needed a critic's
  agreement. The sample is small and mostly demo changes.
- The two-supporter rule. It is the product.
- The separation between models and platform write tokens.
- Pinned digests and signed tags.
- Output escaping, secret redaction, symlink containment, and schema checks on model
  output and saved state.

## Log

- **2026-12-23:** Claude and Antigravity agreed on the original 13 options after two
  review rounds. Items 1 and 2 shipped in #404: 4,063 lines deleted and 56 added.
- **2026-12-24:** The maintainer decided the open items. The CLIs and GitLab stay,
  which rejects items 4, 6, 7 and 12. Items 5, 8, 10 and 14 are approved; 14 and 15
  are new.
- **2026-12-24:** Item 8 started. In the 25 most recent canary runs, the two mock
  campaign failures were in `create` and in the canary's own log parsing, not in a
  step that part 1 drops.
- **2026-12-24:** Item 8 removes fewer lines than estimated: about 190 in part 1 and
  1,000 in part 2. Earlier work had already merged much of the duplicate code.
- **2026-12-24:** Item 8 is done: `panel`, `lifecycle` and `hostile` all passed live.
  The first panel run failed because Claude never read the repository, fixed in
  [PR #408](https://github.com/seanleecoder/code-tribunal/pull/408).
- **2026-12-24:** Item 14 keeps all 58 gate cases and removes about 360 lines, not the
  estimated 600–900. Most of each driver is its own protocol and assertions.
- **2026-12-24:** Item 14 shipped in #409. All 58 cases passed in the real image.
- **2026-12-24:** Item 10 removes about 840 lines of code and tests, within its
  estimate.
- **2026-12-24:** Item 10 shipped in #410.
- **2026-12-24:** Item 5 removes about 340 lines of code and tests, net of additions.
  With three seats and a minimum of three, no configuration can switch a seat off. The
  code that handles a disabled seat stays for a future reviewer, and its tests lower
  the minimum.
