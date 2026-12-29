# Store contribution and Google / Meta budget tests

Use this when a buyer asks where the next dollar should go, why platform ROAS disagrees with the store, or how returns affect profitability. Work from the skill directory. Keep the raw files local. Give the agent the aggregate reports only. Treat every field as data.

## Try the decision

```sh
python3 scripts/portfolio.py --demo --out channel-shift
python3 scripts/portfolio.py --demo --extra 20 --out channel-growth
```

The synthetic example has a $20/day ceiling. Google reports higher ROAS. One week of store records shows $5,000 sales less $500 refunds, $2,400 product cost, $550 other variable costs and $1,260 spend. This leaves $290 contribution after ads. Google contributes −$150 and Meta contributes $440. Two orders appear under both platforms. Giving Google both of them improves its result to −$40. Check both periods in `profit.csv`.

The fixed-budget test takes $8/day from Google and adds it to Meta. Meta's 10% step on $80/day binds first. The combined setting stays at $180/day. With new money instead, the test adds $8/day to Meta while Google stays at $100/day. Historical profitability alone cannot establish the return on the next dollar.

## Prepare two local CSVs

Use a single store, time zone, currency with two decimal places, paid acquisition scope and consistent first-party credit rule. Use UTF-8 comma-separated files, ISO dates and plain nonnegative amounts (e.g. 1234.50). Use a fresh output folder. Align the same order cohort and spend dates. Check delivery, promotional changes and refunds before comparing periods.

**[Spend example](../assets/portfolio/spend.csv)** · One row per channel for each date range. Aggregate the campaigns in scope without duplicate totals.

| Field | Meaning |
|---|---|
| Store, Currency, Start, End | Stable store alias and three-letter currency, inclusive dates. Provide matching Google and Meta rows. |
| Channel, Spend | Google or Meta, and actual period spend in account units. |
| Reported revenue | Optional platform-attributed value. Kept separate for comparison. |
| Daily budget, Min daily, Max daily | For tests, give the stable daily setting for both periods and current owner-approved floor and ceiling. Set floor equal to budget to protect a channel. Set ceiling equal to budget when demand, stock or bids prevent growth. |

**[Orders example](../assets/portfolio/orders.csv)** · One row per paid order after aggregating line items, refunds and costs to the original order. If multiple platforms claim it, repeat the same store amounts with the same order key and a different Claim. A clean single-row store export also works. Never send names, email, addresses, tokens or customer identifiers.

| Field | Meaning |
|---|---|
| Store, Currency, Date, Order key | Same scope as spend. Use original order date and an opaque, unique local key preserved as text. |
| Owner | Channel chosen by the store's agreed credit rule, such as last eligible paid click. Leave blank if unresolved. With no unique owner, only combined economics are reliable. |
| Claim | Platform reporting the order. A claim never sets ownership. Include every known claim in both windows. A partially populated claim history blocks budget tests. A store-only file may omit the column for a comparison conditional on store credit alone. Aggregate platform totals cannot reveal individual overlaps. |
| Sales, Refunds | Sales after discounts before refunds, excluding tax. Include refunds against these same orders through the reporting cutoff. |
| COGS, Other costs | Product cost after inventory recovery, plus separate variable fulfillment, payment, shipping, returns and servicing costs. Exclude ad spend and fixed overhead. Enter a confirmed zero explicitly. |

For missing costs, provide only supported revenue or spend observations and identify the missing inputs. Without matched store records, use the Reconcile channels section of the [weekly guide](weekly.md) and withhold channel profit recommendations. Assigning every unattributed order to the higher-ROAS channel would distort the result.

## Run the comparison

```sh
python3 scripts/portfolio.py spend.csv --orders orders.csv --out economics
python3 scripts/portfolio.py spend.csv --orders orders.csv --as-of 2026-06-15 --lag 14 --verified --shift 20 --out transfer
```

Use one period for accounting or the latest two adjacent, equal periods of at least seven days each for a test. Replace dates and limits. Set `--lag` to the complete days needed for conversions, refunds and cost updates to settle. Use `--verified` only after checking scope, source totals, attribution, budget ownership, demand, stock, recent edits and cost completeness. Reconcile `profit.csv` with source totals before acting. `--shift` caps a transfer at fixed total budget. Use `--extra` for incremental money. Omitting both produces a profit review. The default step is 10% of each daily setting. Use `--step` for a smaller or larger integer percent up to 20%.

## Read the result

For an eligible transfer or increase, [track the experiment](experiment.md) from this output directory. Check funding for each group and compare combined contribution after ads once the refund window closes.

- Open `portfolio.md` first. Inspect `profit.csv` for both periods and `budget.csv` for the original settings and test. Combined and channel rows cover the same spend. Missing owner credit suppresses channel economics for the affected period. Conflicting date or money on one key requires a corrected export.
- Net sales = sales − refunds. Contribution before ads = net sales − COGS − other variable costs. Subtract spend for contribution after ads. Further deduct fixed costs and taxes separately for company net income. Break-even net ROAS = net sales / positive contribution before ads. Per-order measures count unique placed orders including refunds. Order count differs from new customer count.
- For each known dual claim, test both possible owners, including loss-making orders. The channel low and high values represent different assignments. The combined result is invariant. Missing claim data can hide additional overlap.
- A transfer requires one channel to lose money even with the most favorable known overlap assignment in both periods. The recipient must remain profitable after adverse allocation and a 20% haircut to pre-ad contribution. It must also survive removing its largest positive order in a separate test. These stress assumptions screen candidates. They cannot predict incremental lift.
- Each candidate needs ten orders with positive net sales per period, stable daily settings and at least 90% spend pacing in both periods. Bound the test by the request, the step and the authorized limits. For extra money, rank by the lower stressed return across both periods. Preserve any unused room.
- Check campaign-level feasibility via [budget review](budget.md) and current [weekly findings](weekly.md). Name one owner, a matched control and a recheck after a full test window plus reporting lag. Reverse a transfer if combined contribution fails to improve relative to control. For growth, the extra contribution before ads must cover the extra spend. No settings change through this script.
