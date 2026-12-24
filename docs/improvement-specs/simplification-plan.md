# Simplification plan

A ranked list of ways to shrink Code Tribunal, with the status of each. It is
written so that any person or coding agent can pick up the work from here.

**This is a proposal, not authorization.** Only items marked *approved* or *done*
have the maintainer's go-ahead. Several items reverse an accepted ADR and need an
amendment first. Do not start an item marked *needs decision*.

## Current state

Last updated: 2026-12-23, against main at `e39656b`.

- **Done:** items 1 and 2, in [PR #404](https://github.com/seanleecoder/code-tribunal/pull/404).
- **In progress:** nothing.
- **Next:** get answers to the [open decisions](#open-decisions). Item 3 and the
  item 4 pilot can start as soon as the maintainer approves them.
- **Check:** Renovate's first grouped pull request is due early on Monday
  2026-12-28 (UTC). Confirm that it groups updates as intended.

## How to continue

1. Read [AGENTS.md](../../AGENTS.md), this page and the ADR that the item changes.
2. Compare this page with `git log origin/main`, open pull requests and other
   worktrees. If they disagree, trust the repository and correct this page.
3. Take the highest-ranked approved item whose dependencies are done. Set it to
   *in progress* with the branch name before starting.
4. Recheck its file list and line estimate. They date from 4.0.0.
5. In the pull request that finishes the item, set it to *done* with the pull
   request link, update [Current state](#current-state) and add a
   [log](#log) line.
6. When every item is done or rejected, move lasting decisions to the
   [index](README.md) and delete this page.

Statuses: *needs decision*, *approved*, *in progress*, *blocked*, *done*, *rejected*.

## Ranked list

Ranked by benefit relative to risk. Line counts are estimated deletions and partly
overlap, so do not add them up.

| # | Idea | Benefit | Risk | Recommendation | Depends on | Status |
|---|---|---|---|---|---|---|
| 1 | Delete historical material and the Cursor probe | about 4,000 lines | Very low: git history keeps it; old links to `main` break | Do now | – | **done**, #404 |
| 2 | Group Renovate into weekly pull requests | Far fewer pull requests | Low: updates land up to a week later; one bad update blocks its group | Do now | – | **done**, #404 |
| 3 | Turn self-review back on, except for Renovate | Real evidence for items 4, 9 and 11 | Low: model cost on each push | Do now | – | needs decision |
| 4 | Replace the agent CLIs with direct OpenRouter calls | about 12,000 lines net; ends the Claude Code redistribution question; removes about half of dependency updates | High: review quality may drop; the project owns retries, context limits and tool calls | Pilot, then decide | pilot | needs decision |
| 5 | Retire the Cursor seat | about 450 lines, one credential | Low: reverses the 2026-12-23 decision to wait for Grok | Yes, in 5.0.0 | – | needs decision |
| 6 | One image and three jobs: prepare, panel, post | about 1,500 lines, fewer handoffs | Medium: one crash can lose the whole panel; no rerun of a single seat | Only with 4 | 4 | needs decision |
| 7 | Drop GitLab | about 5,000 lines and the image-substitution gap | High if anyone uses it, otherwise low; hard to undo | Only if there is no private use | – | needs decision |
| 8 | Shrink the Candidate Canary | about 3,500 lines, shorter releases | Medium: platform bugs may reach a release | Yes, after 4 | 4, 7 | needs decision |
| 9 | Drop reply commands, automatic resolution and the GitHub resolve token | 1,500–2,000 lines, easier setup | Medium: people resolve fixed threads by hand; `wontfix` and `refuted` go away | Lean yes, as one bundle | – | needs decision |
| 10 | Trim configuration, internal schemas and developer tooling | about 1,500 lines | Low to medium: breaks custom configurations | Yes, in 5.0.0 | 4, 7 | needs decision |
| 11 | Remove the state ledger; keep state in thread markers only | about 4,000 lines | High: duplicate threads, lost dispositions and FYI identity | Wait for evidence | 3, 9 | needs decision |
| 12 | Drop container images and install on the runner | 1,500–2,000 lines, simpler releases | High: less isolation; depends on runner Python and PyPI at job time | Last | 4, 7 | needs decision |
| 13 | Freeze or archive the project | Ends all upkeep | Total: pinned tools go stale | Only if interest is gone | – | needs decision |

Prune tests with the code they cover, not as a separate project (audit item S18).

## Open decisions

| Question | Why it matters | Answer |
|---|---|---|
| Does anyone run this on a private GitLab? | Decides item 7. If GitLab is the main use, consider dropping GitHub instead. | open |
| Should the item 4 pilot start? | It is the largest cut and sets the scope of 5.0.0. If yes, stop investing in the Grok seat ([PR #358](https://github.com/seanleecoder/code-tribunal/pull/358)). | open |
| Turn self-review on? | Needs the repository variable `AI_REVIEW_MANUAL` changed and a Renovate filter in the caller. | open |
| Retire Cursor now or wait for Grok? | Item 5 closes COMPAT-015 before its 2027-03-31 review. | open |

## Order of work

1. **Now:** item 3, then the item 4 pilot.
2. **Decide together:** items 4, 5 and 7. They define 5.0.0 and settle how much of
   items 6, 8, 10 and 12 is left.
3. **Build 5.0.0:** 4, then 5 and 7, then 6, 8, 9 and 10. Each pull request should
   change one major boundary.
4. **Revisit last:** items 11 and 12.

## Notes for each open item

### 3. Self-review

`AI_REVIEW_MANUAL` has been `true` since 2026-07-15. Of 635 self-review runs from
2026-09-01 to 2026-12-23, 630 were skipped and 3 succeeded. Add an actor filter to
[`ai-review.yml`](../../.github/workflows/ai-review.yml) so that Renovate pull
requests stay skipped.

### 4. Direct OpenRouter calls

All three active seats already call OpenRouter
([`reviewers.py`](../../ai-review/src/ai_review/reviewers.py)), so the CLIs supply
only an agent loop. A seat would become a model.

Pilot arms, all on the same models:

- **A:** the current CLIs.
- **B:** an in-house read-only tool loop. About 1,400 new lines. The logic in
  [`codex_repo_tools.py`](../../ai-review/src/ai_review/codex_repo_tools.py) can be
  reused, but it needs a new source for `rg`, which now comes from the Codex package.
- **C:** the diff plus bounded full changed files in one structured call. About 300
  new lines and no repository tools, but it misses bugs whose proof is only in
  untouched files.

Pilot corpus: about 30 known or seeded bugs, at least 8 of them needing evidence
outside the changed files, and about 10 clean diffs. Repeat each run.

To pass, an arm must:

- produce valid output on every run;
- lose no more than about 15 points of recall against arm A;
- report no more false findings on the clean diffs than arm A.

The sample only screens for large regressions. Before deleting the CLIs, run the
winner beside them on real pull requests for a few weeks (needs item 3).

If it is adopted, delete the CLI adapters and codecs, `opencode_client.py`,
`canary_repo_read.py`, the `scripts/smoke_*` image gates, the npm lock, the CLI
licence texts, the reviewer Dockerfile and their tests. This needs a new ADR that
amends ADR-0003, and a major version.

Weaker fallback: keep only OpenCode for all three models. It keeps the Node build
stage, the npm lock, OpenCode's licence burden, the loopback client and its gates,
and rules out the small single image.

### 5. Cursor seat

Remove the registry entry and `paused` field, `adapters/cursor.sh`, the config and
template plumbing, `CURSOR_API_KEY`, and the separate `GITLAB_ISOLATION_SECRETS`
list. Keep `test_temporary_compatibility.py`: it guards the whole register, not
just Cursor. Needs an ADR-0003 amendment.

### 6. One image, three jobs

`prepare` holds the platform read token, `panel` runs review, critique and consensus
with only the OpenRouter key, and `post` holds the platform write token. Do not do
this while the CLIs remain: trusted stages would then carry them. Amends ADR-0001.

### 7. GitLab

Remove the platform client, CI template, `pipeline_trust.py`, `canary_gitlab.py`,
the hostile campaign, the install guide, the GitLab branches in `input_bundle.py`
and their tests. Amends ADR-0001 and ADR-0003.

### 8. Candidate Canary

Target one live lifecycle script per platform and one real panel run. Keep some live
checks: test fakes cannot prove token scope, GraphQL thread resolution or registry
pulls. Amends ADR-0004.

### 9. Commands, automatic resolution and the resolve token

Remove these together. Automatic resolution also resolves threads through
`AI_REVIEW_GITHUB_RESOLVE_TOKEN`, so the token cannot go first. A thread that a
person resolves must then suppress reposting by itself. Reopens S13.

### 10. Configuration and tooling

Candidates: per-stage timeouts and caps, internal-only schemas,
`check_dev_tools.py`, the packaged smoke suite and the Lychee installer. Keep the
Termux Ruff installer or move it to dotfiles, because development happens on
Termux. Do not switch to `lycheeverse/lychee-action`; ADR-0004 decision 9 records
why it was rejected.

Also possible at any time: `scan_evidence_leaks.py`, which the
[runbook](../evidence/RUNBOOK.md#leak-audit) still uses, and COMPAT-014 once its
removal condition holds.

### 11. State ledger

Reopens a call that the [audit](simplification-audit/README.md) records as rejected.
Look at it again only after item 9 has shipped.

### 12. No container images

First prove that a called reusable workflow can fetch its own code at its own SHA.
Otherwise the second pinning commit in the release process comes back. Amends
ADR-0001 and ADR-0004.

## Do not cut

- The critique round. In 9 sampled runs, 6 of 10 surfaced findings needed a critic's
  agreement. The sample is small and mostly demo changes.
- The two-supporter rule. It is the product.
- The separation between models and platform write tokens.
- Pinned digests and signed tags.
- Output escaping, secret redaction, symlink containment, and schema checks on model
  output and saved state.

## Log

- **2026-12-23:** Claude and Antigravity agreed on the options behind this list
  after two review rounds. The maintainer approved items 1 and 2, which shipped in
  #404: 4,063 lines deleted and 56 added.
