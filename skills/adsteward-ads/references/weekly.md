# Weekly review and client update

Start with **What to check first** in `weekly.md`. If tracking, lag or the roster needs verification, resolve that before ranking spend. Otherwise the first three checks prioritize positive gaps to the buyer's CPA ceiling, then campaign contribution where available and spend. Without a target, use adverse contributions or diagnostic flags. Each Meta ad set enters once. Check the individual ads in the evidence below it.

For example, Generic spent $1,620 on 18 purchases against a $40 ceiling, a $900 gap. Across the full Google example, $2,780 on 65 purchases leaves a $180 gap after other campaigns offset part of the excess. Compare the two figures before quoting a total. Generic's own CPA rose $60. At its previous purchase rate the new click price adds $8.70. The change in purchases per click adds $51.30. Its contribution to the blended account change is a separate $15.31.

## Choose the strongest available input

Use adjacent equal windows ending on the last mature account-local day. Reconcile totals against each platform first. Confirm outages, promotions, inventory, major edits and changes to conversion goals. Start with [measurement](measurement.md) for unexplained discrepancies.

| Data in hand | What it supports |
|---|---|
| One daily export for 14–63 days | Compare this week with last week and put the movement in context. With at least six suitable prior weeks, check the observed CPA range and median. |
| Two Google campaign exports | Explain blended CPA change. Screen an incremental purchase budget when the required economics are present. |
| Two Meta ad exports with link clicks | Derive ad sets from the same rows, then test whether an individual creative stands out. |
| Only Meta ad sets, product rows or an exclusion summary | Use the corresponding [Meta](meta.md) or [Google](google.md) check. Keep the answer at the supplied level. |
| One period | Describe current concentration, economics and obvious coverage gaps. Request a comparable baseline for change claims. |

## One daily export

Use this route when a buyer wants to know whether a recent move warrants action. From the skill directory, use the [Google campaign](../assets/google-daily/current.csv) or [Meta ad](../assets/meta-daily/current.csv) daily layout. Use one account, one event and one row per active entity per day. Keep stable IDs. For Meta, use link clicks, with Reporting starts and Reporting ends both set to each day's date. Verify account totals against the platform.

```sh
python3 scripts/weekly.py google google-by-day.csv --daily --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --out google-history
python3 scripts/weekly.py meta meta-by-day.csv --daily --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --out meta-history
```

Replace the dates and cost ceiling. Omit `--cpa` when no shared target applies. Pass `--verified` only after confirming event definitions, attribution and tracking. For a walkthrough, run `python3 scripts/weekly.py google --daily --demo --out example`.

1. The last seven days through `--end` are compared with the previous seven. Rows after the cutoff and beyond 63 days are excluded. Each day in the last two weeks needs account coverage. For earlier weeks, history stops at the first missing date. Confirm whether missing rows mean no delivery or a filter. Never fill an unknown day with zeros.
2. Read `weekly.md` and audit `history.csv`. Account and entity figures use the same spend. CPA uses total spend divided by total outcomes. The comparison uses six to eight consecutive **prior** weeks with positive spend and at least ten outcomes per week. A missing or thin week interrupts that series. The current week also needs sufficient volume. Treat the range as descriptive. Check seasonality, promotions and changes in the mix.
3. Apply the buyer's target separately. Inspect the three leading positive target gaps or above-range exceptions. A target gap equals spend minus the target multiplied by outcomes. This measures distance from the goal. Check actual margin and incrementality before valuing an intervention.
4. In the Google example, CPA rises from $30 to $39 inside a $30–$42 range. Generic's $1,155 for 21 purchases is $315 over the cost implied by a $40 target. Seven of its previous eight weeks also missed. Check Generic's query mix and rising CPC first.
5. In the Meta example, the ad set meets its target. Keep the control while CPA is inside or below its historical range, or while history is insufficient. Recheck after another mature week. If the target is missed or CPA rises above the prior range, verify the ad-set driver, stable peers and placements before testing one opening. The next check date includes the stated conversion lag.

Daily frequency, lost share and budget settings cannot represent the full window. Use the paired route below for a budget scenario or whole-window reach and frequency. Keep separate reports for different goals.

## Two whole-window exports

With an authorized AdSteward connection, [read the two weeks directly](connected.md) in the client. Use both returned periods so that ads or campaigns absent from this week remain visible in the comparison.

Follow the [export contract](export.md). Run either walkthrough with no account. These are independent synthetic examples.

```sh
python3 scripts/weekly.py google --demo --out google-week
python3 scripts/weekly.py meta --demo --out meta-week
```

Try the Google demo again with `--lag 14 --as-of 2026-06-05` in a fresh output folder. The May 28 window first clears on June 12. Use `--lag 14 --as-of 2026-06-12` to see the budget check after the full delay.

For local exports, substitute the buyer's dates and limits. Here the last complete reporting day is May 28. The export on June 5 leaves seven complete days for late conversions. Add `--verified` only after reconciling event definitions, attribution and tracking.

```sh
python3 scripts/weekly.py google campaigns.csv --previous campaigns-prior.csv --end 2026-05-28 --days 7 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --roas 4 --headroom 35 --out week-google
python3 scripts/weekly.py meta ads.csv --previous ads-prior.csv --end 2026-05-28 --days 7 --as-of 2026-06-05 --lag 7 --currency USD --out week-meta
```

Read `weekly.md` for the joined decision. Follow relative links to the underlying reports and use source rows in each `review.csv` to audit the calculation. The short review highlights up to five ad sets or budget rows. Check the entire table for material exceptions. Adding spend across the reports would count it twice.

- **Google.** Use [current](../assets/current.csv) and [prior](../assets/previous.csv) headers. Omit both `--roas` and `--headroom` for diagnosis alone. The integrated budget step needs explicit Purchases, matched purchase value, identical campaign lists, mature tracking and the [budget fields](budget.md). Campaign-level risks are applied before distributing the pool. Inspect the largest adverse CPA contribution and the largest offset. A query or SKU conclusion requires separate matching exports.
- **Meta.** Use [current](../assets/meta-creative-fatigue/current.csv) and [prior](../assets/meta-creative-fatigue/previous.csv) headers. Check whether the parent ad set supports the proposed ad test. A standalone ad flag is a candidate. The weekly decision also requires a comparable peer, stable roster and an ad-set CPA increase led by link CTR. Verify placement mix before acting. Use campaign-level inputs for budgets.

## Check last week's change

For a Google capped increase or a Meta opening test, [prepare a daily log](experiment.md) from the complete output directory. Carry the plan forward. Compare actual settings and simultaneous groups before recommending a repeat or reversal.

## Reconcile channels

With paid-order costs and aligned channel spend, use the [portfolio workflow](portfolio.md) to reconcile refunds, deduplicate orders and evaluate a budget test. Provide only the resulting aggregates to the agent.

Match spend dates, taxes, geography, account currency and business scope. If a common source reports deduplicated paid acquisitions, divide aligned paid spend by that count. If it only gives all new customers, label the result blended acquisition cost across paid and organic. Keep attributed platform purchases separate.

Example with $700 on Google and $500 on Meta. The platforms claim 19 and 17 purchases respectively. If the store has 30 distinct paid orders across those channels, the common order CPA is $40. The six-count gap alone cannot identify overlap or a faulty pixel. Compare reporting dates and attribution before moving spend.

## Write for the decision maker

Lead with one action. Include the amount at stake, denominator, main alternative explanation, owner, and date or condition for a recheck. For provisional data, prioritize a measurement task. Keep the next experiment to one variable. End with the evidence links.

Example based on the Google walkthrough

> Check Generic's mobile checkout and purchase event first. Generic explains $15.31 of the $16.63 CPA increase. Its event rate fell 57% while CPC rose 29%. Break out device and query mix before changing bids. Hold the $28/day left after the modeled Brand test. Confirm incremental demand before trying the $7 increase. Review after seven complete days plus the seven-day reporting lag.
