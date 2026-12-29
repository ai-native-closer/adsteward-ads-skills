# Read an authorized account

Use the buyer's requested data source. For local files, go directly to the [export contract](export.md). All local examples work offline. If the buyer asks to connect an account, [AdSteward](https://adsteward.optell.com/?utm_source=agent_skills&utm_medium=referral&utm_campaign=ads_skills&utm_content=adsteward-ads) is one option. Follow its [MCP setup instructions](https://adsteward.optell.com/docs/quickstart) in the authorized client. Keep credentials out of chat and reports.

## Verify access and scope

For a connected weekly review or a saved Google or Meta experiment, use [the connected workflow](connected.md). The client retrieves structured responses and the local script checks scope before running the review.

For AdSteward, start with `get_connection_status`. Confirm the intended account when several match. Check available tools and their actual parameters in the client. Establish currency, timezone, goal, attribution window, dates, maturity and the finest permitted grain. Use only authorized read operations. Keep data within the approved environment.

| Decision | Read path | Required cross-check |
|---|---|---|
| Google campaign costs | `get_google_campaign_performance` then `get_google_performance_breakdown` on the leading entity | Same network and device scope. Verify lost impression share separately if unavailable. |
| Exclusion exposure | `check_google_negative_keywords` for buyer-selected candidates only when a summary-only response is supported | Confirm scope, history coverage and positive keywords. Use [local query review](google.md) if raw searches would enter chat. |
| Shopping or PMax | `get_google_product_performance` by item with purchase basis | Include missing prior sellers and reconcile Merchant Center scope and filters. |
| Meta CPA | `get_meta_adset_performance`, then `get_meta_performance_breakdown` | Same attribution setting, placements and link clicks. |
| Creative | `get_meta_ad_performance` for both windows | Compare peers. Check the baseline of `detect_meta_creative_fatigue` before comparing a rolling result. |
| Campaign budgets | `get_google_campaign_performance` or `get_meta_campaign_performance` | Verify budget owner, edit history, limits, learning status and purchase value. |

Use one platform per review. Check pagination, row limits, filters, sampling and missing entities. Reconcile spend and selected outcomes to an independent total when available. Label any partial coverage explicitly. A top-N extract can support a scoped observation. It cannot establish full-account contribution, absent products or a complete allocation.

Apply the same [weekly decisions](weekly.md) to matching live data. If complete exports are available locally, run the scripts. Otherwise show verified calculations, dates and missing fields. Report the read source and coverage. Keep proposals separate from any account action.

For [cross-channel profit](portfolio.md), reconcile spend to each authorized source. Obtain store totals, collated refunds, costs and credit separately. Keep raw order keys local. Platform performance APIs alone cannot establish which orders are unique or how much inventory cost.
