# Meta funnel and creative review

Use [weekly review](weekly.md) when two comparable ad exports are available. The ad-set bridge and creative check then use identical traffic. Use the commands below for a narrower decision. Substitute actual dates, currency and lag, then add `--verified` after the [measurement checks](measurement.md).

## Locate the change

```sh
python3 scripts/meta_funnel.py sets.csv --previous sets-prior.csv --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --out funnel-check
```

Use [ad-set exports](../assets/meta-ads-audit/current.csv) with campaign, ad set, spend, impressions, link clicks and a single outcome. Compare identical attribution windows. For lead generation select a consistent form event explicitly and then assess [lead quality](leads.md).

With rates as decimals, CPA = CPM / (1,000 × link CTR × outcomes per link click). Substitute current CPM, then current CTR, then current outcomes per click into the prior calculation. Subtract consecutive estimates to get each dollar effect. The order affects the allocation. View-through outcomes can make outcomes per click differ from a click cohort conversion rate.

| Largest upward effect | Check next | What changes the action |
|---|---|---|
| CPM | Compare like placements, audience, region, reach, season and auction competition. | An expensive placement gaining share can explain aggregate CPM even when each placement is stable. |
| Link CTR | Compare delivery mix and peer ads in the same ad set. | An isolated decline supports a creative test once corroborated. A group-wide decline calls for a placement and audience check. |
| Outcomes per click | Trace link clicks → landing views → key action → paid orders or qualified leads. | A loss before landing views suggests speed, redirects or tracking. A loss at checkout calls for stock, price, payment and event checks. |

Hold driver selection when either period has fewer than ten events or the delivery baseline is unstable. With zero clicks or outcomes, trace the missing step and show counts.

## Evaluate one creative

```sh
python3 scripts/creative_fatigue.py ads.csv --previous ads-prior.csv --end 2026-05-28 --as-of 2026-06-05 --lag 7 --currency USD --out creative-check
```

Use [ad-level rows](../assets/meta-creative-fatigue/current.csv) with stable IDs. Use only whole-window ad frequency. Summing daily frequencies or unique reach across ads would double-count people.

- Start with 1,000 impressions per period and 20 earlier link clicks. Screen a relative link CTR loss of at least 20%. For an individual test require ten outcomes each period and a CPA increase of at least 20%. These are triage thresholds. Review uncertainty before acting.
- Count comparable peers under the same campaign and ad set. An ad without a baseline cannot corroborate a decline. When two or more fall together, check reach saturation, placement mix, audience edits and CPM first.
- For an isolated candidate, confirm a stable peer and a parent CTR problem. Inspect same-placement results. If the decline disappears within placements, address delivery mix. Preserve the original for comparison.

## Design the readout

Example. An ad's link CTR goes from 2% to 1%, CPA from $32.80 to $65, while a peer holds CTR. Test a new first shot showing the outcome earlier. Keep the rest of the video, offer, audience and landing page fixed. Compare mature cost per business outcome at comparable exposure. Decide the minimum improvement and spend limit before starting. Revert if qualified cost or contribution breaches the agreed limit even when CTR improves. Use the [experiment brief](plan.md) for the readout.
