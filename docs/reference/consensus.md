# Deterministic consensus

Consensus turns validated reviewer evidence into one deterministic `consensus.v3`
artifact. It reads no saved state and does not decide whether a change may merge.

## Inputs and eligibility

Consensus rejects an outcome that is malformed, duplicated, from the wrong run or
configuration, or from the wrong seat; see
[admission rules](artifacts-and-schemas.md#outcomes-and-admission). A successful batch
whose findings were all dropped does not count as a working seat and cannot help
resolve an older finding.

## Grouping and independent support

Findings are grouped by path, category, side, context hash, fingerprints and symbol,
never by similar wording. Severity, then stable IDs and content, orders findings for
caps and picks each group's representative. Arrival order has no effect.

A group's supporters are:

- the reviewers that reported it;
- the critics whose verdict is `agree` and that did not report it.

Each reviewer counts once, and none can support its own finding by critiquing it.

The first matching rule decides:

| Condition | Decision |
|---|---|
| A majority of eligible independent critics call it noise | `fyi` |
| At least two reviewers support it | `surface` |
| Otherwise | `fyi` |

Eligible critics are those that completed critique and did not report the finding.
Severity changes none of this. Noise means low value, not wrong, so a demoted group
gets no thread but stays in the summary with its noise count. No group is dropped.

- A `dispute` is shown with the group but removes no support.
- A `duplicate` only affects grouping.
- If a critic gave several verdicts on one group, the strongest counts:
  `noise > dispute > duplicate > agree`.
- A critic's severity suggestion is shown with its dissent and changes nothing.

## Panel degradation

| Panel status | Meaning |
|---|---|
| `full` | Every enabled review seat produced a usable batch |
| `degraded` | At least one seat did, but not all |
| `failed` | No seat did; consensus exits 3 |

Panel status never changes the support rule. Resolving absent findings depends only on
`panel.min_successful_reviewers_for_resolution` and the number of eligible seats.

Tests: [`test_consensus_groups.py`](../../ai-review/tests/unit/test_consensus_groups.py),
[`test_grouping.py`](../../ai-review/tests/unit/test_grouping.py) and
[`test_golden_consensus.py`](../../ai-review/tests/contract/test_golden_consensus.py).
