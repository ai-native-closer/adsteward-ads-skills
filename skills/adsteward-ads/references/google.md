# Google Ads diagnosis

Run from the skill directory. Use [export rules](export.md) for dates, currency, goal selection and maturity. The commands below are provisional until the operator confirms tracking and attribution and adds `--verified`. Use separate output directories and the buyer's real thresholds.

## Trace the blended movement

```sh
python3 scripts/google_campaigns.py current.csv --previous previous.csv --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --out campaign-check
```

Include campaign IDs, cost, impressions, clicks and the selected outcomes. [Example](../assets/google-ads-audit/current.csv). Use [weekly review](weekly.md) to carry these findings into purchase budget modeling.

Compute blended CPA from totals. A campaign contributes (change in spend − prior blended CPA × change in outcomes) / current total outcomes. The contributions reconcile the blended change, including entrants and exits. Missing campaigns require a filter and migration check. Undefined denominators block the comparison.

- For a material adverse contribution, split CPC from outcomes per click. Compare devices, networks, brand mix and landing destinations independently. If a new device mix explains most of the change, isolate within-device performance before recommending a bid adjustment.
- When Search lost impression share to rank is at least 10% and dominates budget loss, check relevance, page experience and bidding constraints first. A censored value such as <10% is unknown. Verify delivery and margin before treating budget loss as headroom.
- For zero outcomes, compare CPC / target CPA with the one-sided 95% upper rate 1 − 0.05^(1/clicks). This screen assumes independent clicks and at most one outcome per click. Tracking problems or multiple outcomes per click invalidate that interpretation.

## Review a possible exclusion

Use the summary the buyer selected. The buyer runs the [local comparison](https://github.com/ai-native-closer/adsteward-ads-skills#local-exclusion-review) in their own environment. Their detailed reports stay there. The agent reads only the output of this validator, passing the selected path as one argument.

```sh
python3 scripts/read_summary.py query-check/agent-summary.json
```

If validation fails or the script is unavailable, ask for the aggregate output by row. Never inspect the rejected file, raw exports, local HTML, workbooks or query feeds. Report how many candidates are shown, which scope was checked and which counts are unknown.

Compare equal tokens for exact, ordered consecutive tokens for phrase and all distinct tokens in any order for broad. The exposures overlap. In the synthetic example, the same candidate exposes six historical conversions under exact and 94 under phrase. A current zero can hide past customers. Ask the operator to check positive keywords, intent, prior exclusions, promos, missing queries and offline imports. For shared lists check every attached campaign. Verify punctuation, variants and unsegmented languages in the platform. A flag supports human review only.

## Check a PMax or Shopping product

```sh
python3 scripts/products.py items.csv --previous items-prior.csv --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --cpa 40 --out product-check
```

Use campaign, item ID as text, clicks, cost and purchases. Include availability and title where possible. [Example](../assets/pmax-product-audit/current.csv). Match Merchant Center scope, country and variant. Preserve leading zeros. Verify purchase-only conversions before using `--event-column Conversions`.

1. Reconcile a missing row against product IDs, feed approvals, inventory, listing groups and report filters. Preserve the distinction between absent, zero delivery and paid clicks with no purchases.
2. For a prior seller with five or more purchases within target and a material zero now, check pricing, promotions, mobile variant selection, stock and checkout before proposing a cut.
3. Validate margin and return rates by item. Product-row spend can omit other PMax inventory. Reconcile that gap before extrapolating to campaign spend.

Return the leading entity, both periods, contribution or exposure, competing explanation and next evidence needed. Keep campaign, query and product totals separate.
