# Weekly review and client update

## Choose the strongest available input

Use adjacent equal windows ending on the last mature account-local day. Reconcile totals against each platform first. Confirm outages, promotions, inventory, major edits and changes to conversion goals. Start with [measurement](measurement.md) for unexplained discrepancies.

| Data in hand | What it supports |
|---|---|
| Two Google campaign exports | Explain blended CPA change. Screen an incremental purchase budget when the required economics are present. |
| Two Meta ad exports with link clicks | Derive ad sets from the same rows, then test whether an individual creative stands out. |
| Only Meta ad sets, product rows or search terms | Use the corresponding [Meta](meta.md) or [Google](google.md) check. Keep the answer at the supplied level. |
| One period | Describe current concentration, economics and obvious coverage gaps. Request a comparable baseline for change claims. |

## Run from the skill directory

Follow the [export contract](export.md). Run either walkthrough with no account. These are independent synthetic examples.

```sh
python3 scripts/weekly.py google --demo --out google-week
python3 scripts/weekly.py meta --demo --out meta-week
```

For local exports, substitute the buyer's dates and limits. Here the last complete reporting day is May 28. The export on June 5 leaves seven complete days for late conversions. Add `--verified` only after reconciling event definitions, attribution and tracking.

```sh
python3 scripts/weekly.py google campaigns.csv --previous campaigns-prior.csv --end 2026-05-28 --days 7 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --roas 4 --headroom 35 --out week-google
python3 scripts/weekly.py meta ads.csv --previous ads-prior.csv --end 2026-05-28 --days 7 --as-of 2026-06-05 --lag 7 --currency USD --out week-meta
```

Read `weekly.md` for the joined decision. Follow relative links to the underlying reports and use source rows in each `review.csv` to audit the calculation. The short review highlights up to five ad sets or budget rows. Check the entire table for material exceptions. Adding spend across the reports would count it twice.

- **Google.** Use [current](../assets/current.csv) and [prior](../assets/previous.csv) headers. Omit both `--roas` and `--headroom` for diagnosis alone. The integrated budget step needs explicit Purchases, matched purchase value, identical campaign lists, mature tracking and the [budget fields](budget.md). Campaign-level risks are applied before distributing the pool. Inspect the largest adverse CPA contribution and the largest offset. A query or SKU conclusion requires separate matching exports.
- **Meta.** Use [current](../assets/meta-creative-fatigue/current.csv) and [prior](../assets/meta-creative-fatigue/previous.csv) headers. Check whether the parent ad set supports the proposed ad test. A standalone ad flag is a candidate. The weekly decision also requires a comparable peer, stable roster and an ad-set CPA increase led by link CTR. Verify placement mix before acting. Use campaign-level inputs for budgets.

## Reconcile channels

Match spend dates, taxes, geography, account currency and business scope. If a common source reports deduplicated paid acquisitions, divide aligned paid spend by that count. If it only gives all new customers, label the result blended acquisition cost across paid and organic. Keep attributed platform purchases separate.

Example with $700 on Google and $500 on Meta. The platforms claim 19 and 17 purchases respectively. If the store has 30 distinct paid orders across those channels, the common order CPA is $40. The six-count gap alone cannot identify overlap or a faulty pixel. Compare reporting dates and attribution before moving spend.

## Write for the decision maker

Lead with one action. Include the amount at stake, denominator, main alternative explanation, owner, and date or condition for a recheck. For provisional data, prioritize a measurement task. Keep the next experiment to one variable. End with the evidence links.

Example based on the Google walkthrough

> Check Generic's mobile checkout and purchase event first. Generic explains $15.31 of the $16.63 CPA increase. Its event rate fell 57% while CPC rose 29%. Break out device and query mix before changing bids. Hold the $28/day left after the modeled Brand test. Confirm incremental demand before trying the $7 increase. Review after seven complete days plus the seven-day reporting lag.
