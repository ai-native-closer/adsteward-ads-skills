# Budget pacing and incremental tests

When choosing between Google and Meta, start with [store contribution and cross-channel budgets](portfolio.md). Check the proposed recipient's campaign constraints below before suggesting any actual setting.

## Work from the actual constraint

Separate a monthly spend objective from the decision to grow a campaign. Confirm timezone, complete days, billing basis, committed spend, expected refunds, inventory and the daily owner of each budget. For a hard cap reserve a buffer for reporting delay and overdelivery.

Example. A $12,000 limit with $8,100 posted, $300 committed outside existing campaigns and nine days left permits $400/day before any safety buffer. A $370/day run rate leaves up to $30/day. A $600 unreported-spend reserve would reduce the allowance to $333.33/day, eliminating expansion room. For uneven schedules distribute remaining money by planned weekday or promotion weights.

For a cut, rank reversible losses first. Check tracking and availability, separate brand and retargeting, preserve agreed experiments, then quantify the reduction needed against controllable daily budgets. Record the original settings and the condition for restoring them. The script below models increases in cents-based currencies only.

## Model increases

For Google with campaign clicks and impressions use [weekly review](weekly.md) to carry rank, cost and budget change conflicts into the allocation. For a dedicated purchase review on either platform use two comparable campaign-level exports.

```sh
python3 scripts/scaling.py purchases.csv --previous purchases-prior.csv --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --roas 4 --headroom 35 --step 10 --min-events 10 --out budget-check
```

Follow the [export contract](export.md). Add `--verified` after confirming the event, attribution and lag. Replace example values with the buyer's economics. Use [sample headers](../assets/ads-scaling-advisor/current.csv). Supply purchases and matched purchase value, current delivery status, Daily budget, Budget type, Days since edit and Budget limited. Source missing operational fields from change history and budget settings. Leave unknowns unconfirmed.

1. Verify an active campaign owns an individual daily budget. Shared, lifetime and ad-set budgets require owner-level analysis. Confirm stable delivery for at least the complete window, a minimum of seven days. Check learning status and concurrent edits.
2. Require confirmed budget limitation and spend at least 90% of the current daily setting on average. Investigate rank, bid, inventory or audience limits first. A high return from one purchase cannot establish repeatability.
3. Check both mature periods against the purchase count floor, revenue ROAS minimum and optional CPA ceiling. Stress current revenue by a 20% reduction. Rerun with margin-adjusted values or a revised floor if returns materially change the outcome.
4. Rank survivors by the lower of the two ROAS values. Allocate at most the selected percentage per budget (default 10%, maximum 20%) and the remaining daily pool. Reconcile currency rounding. Unallocated room may remain.
5. Confirm incrementality, overlap and order concentration. Historical average return can exceed marginal return. Present each candidate as a test with a maximum cost, explicit owner, prior setting, proposed setting and rollback trigger.

Example. A $70 daily campaign qualifies for a 10% step under $35 of headroom. A second campaign loses 31% of Search impression share to rank and 4% to budget. Investigate rank first. The first campaign can model $77/day with $28/day held back. Check incremental demand before increasing branded search.

After an operator runs a test, compare a full mature window with a matched control, net contribution and total account performance. Reverse when the agreed guardrail fails or the spend limit is reached. Never apply account changes from this skill.
