# AdSteward Ads Skills

Six free, read-only reviews for Google Ads and Meta Ads. Bring CSV exports or try the synthetic examples. Each skill runs independently in a local Python environment and produces a browser report plus a spreadsheet-ready evidence table.

**Would you block a search that spent $175.70 without a conversion in 30 days?** In this sample, an exact negative for `tent` matches 6 conversions over 90 days in the same ad group. A phrase negative matches 94, including 57 from `backpacking tent` alone. Expand a search term's details to see which queries each match type would block.

![Sample report showing how a search-term exclusion can affect converting queries](examples/negative-review.png)

## Choose a review

| Question | Skill and sample inputs | What to look for in the example |
|---|---|---|
| Can I exclude this query? | [negative-keyword-guard](skills/negative-keyword-guard/) | Compare three match types over 90 days. Catch reversed word order and brand collisions. |
| Why did my blended CPA increase? | [google-ads-audit](skills/google-ads-audit/) | One campaign accounts for $15.31 of a $16.63 change. Reconcile account mix, cost per click and event rate. |
| Did the auction get more expensive? | [meta-ads-audit](skills/meta-ads-audit/) | Separate CPM, link CTR and events per click. See each contribution in account currency. |
| Which ad needs a new hook? | [meta-creative-fatigue](skills/meta-creative-fatigue/) | Compare five ads. Only one qualifies for an isolated test. Two peers drop together. |
| Why did a bestseller stop selling? | [pmax-product-audit](skills/pmax-product-audit/) | Separate stalled, missing, unavailable and low-volume items in Shopping or Performance Max. |
| Where could I test another $35/day? | [ads-scaling-advisor](skills/ads-scaling-advisor/) | Model a capped allocation. The 28× campaign has one purchase and gets no increase. |

## Install one skill

For Claude Code, Codex and other [Agent Skills clients](https://skills.sh/docs/cli) with Node.js installed, choose a skill from the table.

```sh
npx skills add ai-native-closer/adsteward-ads-skills --skill negative-keyword-guard
```

To choose several, omit the `--skill` option. If your client accepts ZIP uploads, download an individual skill from [Releases](https://github.com/ai-native-closer/adsteward-ads-skills/releases). Script execution requires a Python-capable environment.

Try this in your agent:

> Use negative-keyword-guard on the bundled example. Show which searches would be affected by excluding “tent” at ad group level. Compare exact, phrase and broad match and explain what is still unknown.

## Run without an AI client

Clone or [download the repository](https://github.com/ai-native-closer/adsteward-ads-skills/archive/refs/heads/main.zip). From its root, use Python 3.10 or later.

```sh
python3 skills/negative-keyword-guard/scripts/review.py --demo --out reports/first-look
```

Open `reports/first-look/report.html` and filter `review.csv` by decision. Use a fresh folder for the next review. For an Excel workbook, install `openpyxl` in the same Python environment and add `--xlsx`.

### Review your own data

Use the CSV headers in the skill’s `assets/` folder as a starting point. Select the same account, purchase goal, currency and attribution window. Keep converters and exact item IDs. The [export guide](tools/export.md) covers aliases, locale, blanks and delayed outcomes. Check each skill’s SKILL.md for extra inputs.

For example, with a 30-day search terms export and a 90-day history ending on the same date, substitute your file paths, dates, spend floor and protected phrases.

```sh
python3 skills/negative-keyword-guard/scripts/review.py recent.csv \
  --history history.csv --days 30 --history-days 90 --end 2026-05-28 \
  --as-of 2026-06-05 --lag 7 --scope group --currency USD \
  --protect Northwind --min-spend 45 --agent-summary --out reports/search-review
```

For search term reviews, `--agent-summary` keeps query text and campaign names out of the console. The agent sees row numbers, calculated decisions and metrics for up to five candidates. Open the local HTML report to inspect all matching searches.

The first pass is provisional. Add `--verified` after checking outcome tracking, scope and attribution. Match counts are historical exposure. Search term reporting can omit queries. Reconcile the input totals, confirm current inventory and review the suggested next check before making decisions.

## Optional live reporting

The included Python scripts only read local files and write local reports. They have no analytics or network calls. If you run them in a hosted AI client, your client's file-handling rules apply.

For a recurring question, [connect AdSteward](https://adsteward.optell.com/?utm_source=github&utm_medium=referral&utm_campaign=ads_skills&utm_content=readme) to an authorized ad account. Follow the [MCP setup guide](https://adsteward.optell.com/docs/quickstart). Each skill names the corresponding read tools. Ask for a coverage check before accepting a live finding. Live tool limits and pricing are [listed separately](https://adsteward.optell.com/pricing).

## Reproduce the checks

```sh
python3 tools/sync.py --check
python3 -m unittest discover -s tests
```

Edit the common engine in `tools/shared.py` and the import guide in `tools/export.md`. Run `python3 tools/sync.py` to copy them into the standalone folders. The tests run the same commands an installed skill uses from an unrelated working directory. The Excel test runs when openpyxl is present.

For a parsing issue, share a synthetic row, headers, the command and the expected decision in [Issues](https://github.com/ai-native-closer/adsteward-ads-skills/issues). Keep customer reports and credentials private.

[MIT License](LICENSE) · Built by AdSteward
