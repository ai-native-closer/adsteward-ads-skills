# Did last week's recommendation work?

Start with the saved recommendation and platform change history. A recommendation alone cannot show what ran. If the buyer only has a before/after export, use the [weekly review](weekly.md) to describe the change and confounders. Reserve the comparison below for two independently assigned, non-overlapping, comparable groups running at the same time with equal eligible traffic. Prefer a randomized platform test. Check the split against the original design.

## Try it offline

From this skill directory, use a fresh output folder each time.

```sh
python3 scripts/experiment.py demo --out follow-up
python3 scripts/experiment.py review follow-up --as-of 2026-06-23 --out pending
```

The demo starts with the [portfolio example](portfolio.md), makes a plan, fills in [synthetic records](../assets/experiment/current.csv) and reviews them on July 7. The demo simulates confirmed measurement. A manual review requires a fresh `--verified` after checking assignment and measurement. Compare the two `readout.md` files. The June 23 review can check settings and spend while refunds are pending. The later result compares $290 and $360 after ads, a $70 difference against a $35 minimum. Each arm represents a separate $180/day market. Running both requires funding for both markets.

## Record the decision before exposure

Use the entire output directory from a [weekly](weekly.md) or [portfolio](portfolio.md) report, including its evidence files. These examples assume the corresponding demos have been run. Adapt the start, spend limit, minimum improvement and event count to the buyer. Never backfill a success threshold after seeing the results.

```sh
python3 scripts/portfolio.py --demo --out channel-shift
python3 scripts/experiment.py plan channel-shift --id channel-shift --start 2026-06-16 --limit 1300 --min-gain 35 --out shift-plan
python3 scripts/weekly.py google --demo --out google-week
python3 scripts/experiment.py plan google-week --id brand --start 2026-06-16 --limit 600 --min-gain 5 --out brand-plan
python3 scripts/weekly.py meta --demo --out meta-week
python3 scripts/experiment.py plan meta-week --id opening --control original --variant closeup --start 2026-06-16 --limit 950 --min-gain 4 --out hook-plan
```

| Eligible recommendation | Actual settings to check each day | Minimum improvement for the full window |
|---|---|---|
| Portfolio transfer or increase | Google and Meta daily budgets together in each market | Test minus control contribution after ads, in account currency. Extra spend counts against the gain. |
| Google `Capped test` | Daily budget for the named campaign | Extra purchases, subject to the purchase ROAS floor and any CPA ceiling. Verify brand cannibalization separately. |
| Meta `Test a new hook` | Local codes for original and challenger. Change only the opening. | Reduction in cost per event, in account currency. Compare total spend / total events with the same outcome and check any CPA ceiling. |

- If several weekly rows qualify, choose `--pick 1` for the first eligible row in the source CSV, counting only the decision shown above. Match the name and ID in `plan.md`. Use a unique experiment ID for each account and test. Use short alphanumeric codes with dots, underscores or dashes.
- The report supplies the test length (seven days for Meta), lag and available CPA or ROAS limits. Use `--days` or `--lag` to allow more time, `--roas` for a higher Google floor, or `--cpa` for a stricter Google or Meta ceiling. Use full account-local days. Confirm the lag covers conversions, refunds and cost updates. The first review date is the day after the last full lag day.
- Set `--limit` to the approved cumulative spend of the **entire test arm**, including its existing spend. Separately confirm total funding, including control, and a live stop rule with the buyer. The script only sees recorded complete days. A full-account budget cannot simply be duplicated across two halves of that account. Use settings approved for each arm or redesign the test.
- Set `--min-events` per arm before starting (default 10). Choose a sample size based on baseline variability and the business effect of interest. This minimum screens sparse data. It provides no power guarantee.
- Preserve `plan.json` and `plan.md`. Check that control settings still match, confirm the launch in change history, then fill the blank `daily.csv`. If the start slipped or another setting changed, plan a fresh window.

## Compare actual delivery

For a Google or Meta test, [refresh daily metrics from a connected account](connected.md) when available. Keep the original plan and verify actual settings against the change history.

Use the prefilled ID, date and currency. Supply one row per day with actual settings and aggregate outcomes for both arms. Use plain decimal numbers in account units with up to two decimal places. Enter zero only when confirmed. Keep unknowns blank. For an unchanged setting, enter what actually ran. Keep order IDs and personal records local.

- For a store, count deduplicated placed orders and sum paid sales less refunds, product and other variable costs **before** ad spend. This contribution may be negative. Enter actual combined Google and Meta spend once in each arm. Count each order in only one arm.
- For Google, enter purchases and purchase value on the original basis. For Meta, use the original event and reconcile event quality, placement mix and equal exposure. Attributed event counts can include up to six decimal places. Use the same attribution window, currency and timezone throughout.
- `--as-of` is the local export date. Only earlier full days count. Refresh the same test dates when conversions or refunds settle. Use `--daily` for a separate snapshot or update the plan's `daily.csv`.

```sh
python3 scripts/experiment.py review shift-plan --daily assets/experiment/current.csv --as-of 2026-06-23 --out first-check
python3 scripts/experiment.py review shift-plan --daily assets/experiment/current.csv --as-of 2026-07-07 --verified --out final-check
```

Both commands pair the example plan with matching synthetic data. For customer data add `--verified` only after the buyer confirms the change log, independent assignments, equal group sizes, comparable demand, stable tracking and offer, no conflicting edits and settled outcomes. Without confirmation, report the checks still needed.

## Explain what to do next

Read `readout.md` and link `decision.csv`. Lead with actual settings, days matched, spend against limit and the first valid review date.

- **Stop** takes priority when recorded test spend exceeds the ceiling or reaches it before the final day. Reconcile delivery. Monitor spend in the platform during the day.
- **Unconfirmed**, **Not implemented**, **Off plan** and **Incomplete** distinguish absent records, unchanged settings, partial execution or drift, and missing dates or fields. Reconcile the actual dates before evaluating performance.
- **Not started**, **Running**, **Wait** and **Verify** withhold the outcome comparison. Finish the planned window and lag. Do not choose an early winner.
- **Roll back** restores the original setting as a recommendation when mature, sufficiently populated results fail a guardrail or show no improvement. **Inconclusive** retains the control when volume or improvement falls short, or one date drives the decision.
- **Keep** supports the tested setting only within the tested scope. Recompute without each paired day. The remaining gain must clear the prorated amount or purchase minimum, or the same CPA reduction for Meta, and still meet the guardrails. This checks sensitivity to one day. It cannot establish significance or causal lift. Check absolute profitability and downstream quality before any expansion.

The account owner makes any changes. Record their actual decision and the next check separately.
