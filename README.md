# AdSteward Ads Skills

Use [AdSteward Ads](skills/adsteward-ads/SKILL.md) to compare Google Ads and Meta Ads profit after returns, plan a budget test and check whether the change paid off. One free install includes cross-channel budgeting, experiment tracking, two weekly workflows, six focused reviews and the field guides below. The scripts run locally with Python 3.10+. Try the synthetic examples without an account.

## Try a review with just SKILL.md

Open the [single file](https://github.com/ai-native-closer/adsteward-ads-skills/releases/latest/download/SKILL.md) in your agent and try this synthetic case. No account, API key or Python required for a small table.

> These are two complete Google Search weeks in USD after conversion lag. The purchase event and tracking are unchanged. Last week I spent $600 on 600 clicks and 30 purchases. This week I spent $720 on 600 clicks and 20 purchases. My target is $30. Why did CPA rise and what should I check before touching bids?

CPA rose from $20 to $36. At the old purchase rate, higher click prices explain $4 of the increase. Fewer purchases per click explain the remaining $12. Check tracked purchases against paid orders by device before changing bids. The $120 gap to target measures exposure.

For full exports, use the complete installation below. Open **What to check first** in the weekly report for up to three checks ranked by exposure. The report flags incomplete comparisons and waits for conversion lag before ranking.

## Install one skill

For Claude Code, Codex and other [Agent Skills clients](https://skills.sh/docs/cli) with Node.js installed, run

```sh
npx skills add ai-native-closer/adsteward-ads-skills --skill adsteward-ads
```

Or download the [complete skill ZIP](https://github.com/ai-native-closer/adsteward-ads-skills/releases/latest/download/adsteward-ads.zip) and [sample reports](https://github.com/ai-native-closer/adsteward-ads-skills/releases/latest/download/sample-reports.zip). Use a client that supports local scripts to run the calculations.

## Review a connected account

> Use my connected Meta account to compare the last two complete weeks after a seven-day conversion lag. What drove purchase CPA? Show the spend you included and flag any lead campaigns.

With [AdSteward connected](https://adsteward.optell.com/?utm_source=github&utm_medium=referral&utm_campaign=ads_skills&utm_content=adsteward-ads), an agent that can pass structured tool results to local Python can prepare the report without a manual CSV export. Two reads cover two weeks. Check included spend, dates, goals and row counts in `weekly.md`. For a saved test, refresh daily outcomes and verify execution against change history. [Connected review guide](skills/adsteward-ads/references/connected.md)

Try the same calculations offline with synthetic responses from the repository root.

```sh
python3 skills/adsteward-ads/scripts/connected.py weekly google --demo --out reports/google-connected
python3 skills/adsteward-ads/scripts/connected.py weekly meta --demo --out reports/meta-connected
```

The Meta example returns $2,741 in spend, including $200 for lead generation. Five ads spent $2,541 on 52 purchases, or $48.87 per purchase. The Google example separates 65 purchases from 75 primary conversions. Both reports show exactly which spend entered the comparison.

## Which channel earns more after refunds?

> Use adsteward-ads on the portfolio example. I can move up to $20/day between Google and Meta. Which channel earns more after costs? Would the answer change if both platforms claimed an order?

| Synthetic store example | Google | Meta |
|---|---:|---:|
| Platform-reported ROAS | 4.57× | 3.57× |
| Store sales after refunds | $2,600 | $1,900 |
| Contribution after product costs, other variable costs and ad spend | −$150 | +$440 |
| Daily budget test | $100 → $92 | $80 → $88 |

Two shared orders turn 42 records into 40 unique purchases. Even if both orders go to Google, it still loses $40. Meta's 10% test limit caps the shift at $8/day. Combined daily budget stays at $180.

```sh
python3 skills/adsteward-ads/scripts/portfolio.py --demo --out reports/channel-shift
python3 skills/adsteward-ads/scripts/portfolio.py --demo --extra 20 --out reports/channel-growth
```

Run from the repository root. Open `portfolio.md` and trace both periods in `profit.csv`. See [store exports and budget assumptions](skills/adsteward-ads/references/portfolio.md) for the two CSV layouts, coverage checks and rollback criteria.

## Did the $8/day shift pay off?

> Check whether the budgets actually changed. Have enough refunds come through to decide? Show me what happens if the best day is removed.

The synthetic follow-up compares two equal-sized markets during the same seven days. Each spent $1,260. Contribution after ads was $290 in the control and $360 in the test. The $70 gain cleared the $35 minimum and still met the prorated minimum after dropping each day in turn.

```sh
python3 skills/adsteward-ads/scripts/experiment.py demo --out reports/follow-up
python3 skills/adsteward-ads/scripts/experiment.py review reports/follow-up --as-of 2026-06-23 --out reports/early-check
```

Compare the two `readout.md` files. On June 23 the budgets can be checked. The first outcome review is July 7, after 14 full days for refunds. This is a business decision rule with a sensitivity check. It cannot prove causal lift.

Use [your saved report](skills/adsteward-ads/references/experiment.md) to plan a channel shift, a Google budget increase or a Meta creative test. The skill checks the daily settings, spend limit, conversion lag, sample size and original performance thresholds before recommending what to keep or reverse.

## Where did this week's CPA change?

> Use adsteward-ads to review the Google demo. Why did my CPA rise? I have $35 a day available. Which campaign could I test, what should I check first and when should I reverse the change?

| Weekly workflow | What the example finds | How that changes the decision |
|---|---|---|
| [Google campaigns](skills/adsteward-ads/references/google.md) → [budget](skills/adsteward-ads/references/budget.md) | Generic explains $15.31 of a $16.63 increase in blended CPA. Another campaign shows strong ROAS but loses 31% of impression share to rank. | Check Generic's tracking and landing pages. Hold the rank-constrained campaign. Model only $7/day for Brand, subject to an incrementality check. |
| [Meta ad sets → creative](skills/adsteward-ads/references/meta.md) | Prospecting's link CTR change adds $15.73 to its CPA. One ad declines against a stable peer. Two Warm ads decline together. | Test Daybreak's first shot after checking placements. Investigate the shared change in Warm before replacing either ad. |

Both workflows use one pair of exports per account. The agent can also work through [launch economics and experiment design](skills/adsteward-ads/references/plan.md), [tracking and attribution](skills/adsteward-ads/references/measurement.md), [lead quality and CRM outcomes](skills/adsteward-ads/references/leads.md) and [cross-channel reporting](skills/adsteward-ads/references/weekly.md). These guides use the business context you provide. All reviews are read-only.

## Is a 30% jump in CPA unusual?

Give the skill one daily export. It compares the latest complete week with up to eight earlier weeks and checks where costs missed the buyer's target. The [Google sample](skills/adsteward-ads/assets/google-daily/current.csv) goes from $30 to $39 per purchase, inside the prior $30–$42 range. One campaign still missed its $40 target in seven of eight prior weeks. Its current CPC rose 37.5% with the same conversion rate.

Try the daily examples from the repository root. Open `weekly.md` for the decision and `history.csv` to trace the weekly totals.

```sh
python3 skills/adsteward-ads/scripts/weekly.py google --daily --demo --out reports/google-history
python3 skills/adsteward-ads/scripts/weekly.py meta --daily --demo --out reports/meta-history
```

Use [your own export](skills/adsteward-ads/references/weekly.md#one-daily-export) with at least 14 days. The range needs six comparable prior weeks. For a purchase budget simulation use the paired campaign exports below.

## Run a weekly review without an AI client

Clone or [download the repository](https://github.com/ai-native-closer/adsteward-ads-skills/archive/refs/heads/main.zip). From the repository root run

```sh
python3 skills/adsteward-ads/scripts/weekly.py google --demo --out reports/google-week
python3 skills/adsteward-ads/scripts/weekly.py meta --demo --out reports/meta-week
```

Open `weekly.md` inside each output folder. Follow the links to the HTML reports and check the source rows in `review.csv`. For Excel, install `openpyxl` and append `--xlsx`. Choose a fresh output folder for each run. See [weekly input requirements and commands](skills/adsteward-ads/references/weekly.md) for your own exports.

## Focused reviews

Each of these six checks is also available as a smaller standalone installation for a single task. The cross-channel budget workflow and weekly reviews are included in the main `adsteward-ads` skill.

**Would you block a search that spent $175.70 without a conversion in 30 days?** In this sample, an exact negative for `tent` matches 6 conversions over 90 days in the same ad group. A phrase negative matches 94, including 57 from `backpacking tent` alone. Expand a search term's details to see which queries each match type would block.

![Sample report showing how a search-term exclusion can affect converting queries](examples/negative-review.png)

| Question | Skill and sample inputs | What to look for in the example |
|---|---|---|
| Can I exclude this query? | [negative-keyword-guard](skills/negative-keyword-guard/) | Compare three match types over 90 days. Catch reversed word order and brand collisions. |
| Why did my blended CPA increase? | [google-ads-audit](skills/google-ads-audit/) | One campaign accounts for $15.31 of a $16.63 change. Reconcile account mix, cost per click and event rate. |
| Did the auction get more expensive? | [meta-ads-audit](skills/meta-ads-audit/) | Separate CPM, link CTR and events per click. See each contribution in account currency. |
| Which ad needs a new hook? | [meta-creative-fatigue](skills/meta-creative-fatigue/) | Compare five ads. Only one qualifies for an isolated test. Two peers drop together. |
| Why did a bestseller stop selling? | [pmax-product-audit](skills/pmax-product-audit/) | Separate stalled, missing, unavailable and low-volume items in Shopping or Performance Max. |
| Where could I test another $35/day? | [ads-scaling-advisor](skills/ads-scaling-advisor/) | Model a capped allocation. The 28× campaign has one purchase and gets no increase. |

### Install a single check

```sh
npx skills add ai-native-closer/adsteward-ads-skills --skill negative-keyword-guard
```

Individual ZIP files are available in [Releases](https://github.com/ai-native-closer/adsteward-ads-skills/releases). Try this question in your agent.

> Use negative-keyword-guard on the bundled example. Show which searches would be affected by excluding “tent” at ad group level. Compare exact, phrase and broad match and explain what is still unknown.

Or run the check from the repository root.

```sh
python3 skills/negative-keyword-guard/scripts/review.py --demo --out reports/first-look
```

Open `reports/first-look/report.html` and filter `review.csv` by decision.

### Review your own data

Use the CSV headers in the skill’s `assets/` folder as a starting point. Select the same account, purchase goal, currency and attribution window. Keep converters and exact item IDs. The [export guide](tools/export.md) covers aliases, locale, blanks and delayed outcomes. Check each skill’s SKILL.md for extra inputs.

### Local exclusion review

Run this comparison on your own computer. The search phrases, campaign names and individual matches belong in your private report. For an AI review, share just the generated `agent-summary.json` or paste the numbered summary from your terminal.

Export 30 recent days and 90 days of history through the same date, including converting searches and zero-conversion rows. Include Campaign, Ad group, Search term, Cost, Conversions and, when available, Conv. value, Keyword and Added/Excluded. Use your actual dates, currency, lag, spend floor and protected phrases. Run from the repository root as shown, or use `scripts/review.py` in the standalone folder and `scripts/search_terms.py` in the full installation.

```sh
python3 skills/negative-keyword-guard/scripts/review.py recent.csv \
  --history history.csv --days 30 --history-days 90 --end 2026-05-28 \
  --as-of 2026-06-05 --lag 7 --scope group --currency USD \
  --protect Northwind --min-spend 45 --out reports/search-review
```

Use `--scope campaign` for a campaign-wide decision and include all its ad groups. To examine one candidate, supply `--candidate` locally as a literal argument. Otherwise the screen selects paid searches at or above the spend floor with zero conversions. `--agent-summary` is still accepted. Console output is now limited by default.

The summary shows up to five candidates, the total count, scope, period, measurement status and match exposure. The agent's reader validates the file before showing any row. To preview the same result locally, run

```sh
python3 skills/negative-keyword-guard/scripts/read_summary.py reports/search-review/agent-summary.json
```

Open `report.html` and `review.csv` privately to inspect every candidate. The row numbers refer to the original export, including its header. Keep these files and any workbook out of chat.

The first pass is provisional. Add `--verified` after checking outcome tracking, scope and attribution. Match counts are historical exposure. Search term reporting can omit queries. Reconcile the input totals, confirm current inventory and review the suggested next check before making decisions.

## Optional live reporting

The included Python scripts only read local files and write local reports. They have no analytics or network calls. If you run them in a hosted AI client, your client's file-handling rules apply.

For recurring campaign reviews, the account owner can [connect AdSteward](https://adsteward.optell.com/?utm_source=github&utm_medium=referral&utm_campaign=ads_skills&utm_content=readme) using the [MCP setup guide](https://adsteward.optell.com/docs/quickstart). Skills use existing, authorized reads. Ask for a coverage check before accepting a live finding. Live exclusion tools can return individual searches, so AI reviews of exclusions use the local summary above. Live tool limits and pricing are [listed separately](https://adsteward.optell.com/pricing).

## Reproduce the checks

```sh
python3 tools/sync.py --check
python3 -m unittest discover -s tests
```

Edit the common engine in `tools/shared.py`, the import guide in `tools/export.md` and each specialist's `scripts/review.py` at its source. Run `python3 tools/sync.py` to refresh the standalone copies and bundle the six modules and their example inputs in `adsteward-ads`. The weekly logic lives in `skills/adsteward-ads/scripts/weekly.py`. The tests run installed entry points from an unrelated working directory. The Excel test runs when openpyxl is present.

For a parsing issue, share a synthetic row, headers, the command and the expected decision in [Issues](https://github.com/ai-native-closer/adsteward-ads-skills/issues). Keep customer reports and credentials private.

[MIT License](LICENSE) · Built by AdSteward
