from shared import (
    Finding,
    Stats,
    amount,
    common_hold,
    divide,
    money_screen,
    overview,
    pct,
    relative,
    run,
)


def analyze(now, old, args):
    spend, events, cpa = overview(now.values())
    _, _, base = overview(old.values())
    result = []
    shared = old.keys() & now.keys()
    missing = old.keys() - now.keys()

    def contribution(x, b):
        if base is None:
            return None
        delta_cost = x.spend - (b.spend if b else 0)
        delta_events = x.conversions - (b.conversions if b else 0)
        return divide(delta_cost - base * delta_events, events)

    if base is not None:
        prev_shared = overview(old[k] for k in shared)[2]
        now_shared = overview(now[k] for k in shared)[2]
        args.notes.append(
            f"Matched campaigns only: CPA {amount(prev_shared)} → {amount(now_shared)}. {len(now.keys() - old.keys())} new rows."
        )
        args.notes.append(
            f"Prior blended CPA {amount(base)}. {len(missing)} prior campaigns absent now. Mix, launches and exits affect attribution."
        )
        args.notes.append(
            "Each contribution equals (change in spend − prior account CPA × change in events) / current account events. Together they reconcile the account CPA change. They measure variance against a common reference, not causality."
        )
    args.notes.append(
        "Lost share uses a 10% triage threshold for uncensored Search data. Compare budget and rank before allocating money. Zero-event CVR limits assume independent clicks with one possible outcome each."
    )
    for key, x in now.items():
        b = old.get(key)
        share = divide(x.spend, spend)
        delta = contribution(x, b)
        rank = x.fields.get("rank_loss")
        budget = x.fields.get("budget_loss")
        extra = {
            "CPA contribution": delta,
            "Spend share": share,
            "Lost budget": budget,
            "Lost rank": rank,
        }
        evidence = f"CPA {amount(b.cpa if b else None)} → {amount(x.cpa)}. "
        if delta is not None:
            evidence += f"{delta:+.2f} to blended CPA. "
        if rank is not None or budget is not None:
            evidence += f"Lost IS to budget {pct(budget)}, rank {pct(rank)}. "
        stop = common_hold(x, args)
        screen = money_screen(x, args)
        if stop:
            decision, action, p = "Hold", stop, 2
        elif not x.conversions:
            if screen:
                evidence += screen[1]
            if screen and screen[0]:
                decision, action, p = (
                    "Trace zero events",
                    "Reconcile tracking, lag and search intent. Inspect queries before exclusions.",
                    1,
                )
            else:
                decision, action, p = (
                    "Limited evidence",
                    "Confirm clicks, goal and target CPA. Check attribution before judging.",
                    2,
                )
        elif args.cpa and x.cpa > args.cpa:
            p = 1 if x.conversions >= 10 else 2
            decision = "Above target" if p == 1 else "Watch sample"
            action = "Inspect query mix and landing pages before bids."
            if b and x.cvr is not None and b.cvr:
                cpc = divide(x.spend, x.clicks)
                cpc_before = divide(b.spend, b.clicks)
                evidence += f"CPC change {pct(relative(cpc, cpc_before))}, event rate change {pct(relative(x.cvr, b.cvr))}."
                if relative(x.cvr, b.cvr) < -0.15:
                    action = (
                        "Check event tracking and landing pages by device before bids."
                    )
        elif rank is not None and rank >= 0.10 and (budget is None or rank >= budget):
            decision, action, p = (
                "Rank pressure",
                "Inspect ad relevance, landing experience and bid constraints.",
                2,
            )
        elif (
            budget is not None
            and budget >= 0.10
            and rank is not None
            and args.cpa
            and x.conversions >= 10
        ):
            decision, action, p = (
                "Budget pressure",
                "Verify marginal returns, demand and bid constraints before testing headroom.",
                2,
            )
        else:
            decision, action, p = (
                "Monitor",
                "Review objective, brand mix and any missing Search share columns.",
                3,
            )
        result.append(Finding(x, decision, evidence.strip(), action, p, b, extra))
    for key in sorted(missing):
        b = old[key]
        x = Stats(b.name, b.scope, {}, value=None, clicks=None, impressions=None)
        delta = contribution(x, b)
        proof = f"Previously {amount(b.spend)} spend for {b.conversions:g} events. Absent now."
        if delta is not None:
            proof += f" {delta:+.2f} to blended CPA from the mix change."
        result.append(
            Finding(
                x,
                "Missing now",
                proof,
                "Check filters, delivery or a campaign migration. Verify account totals.",
                1,
                b,
                {"CPA contribution": delta},
            )
        )
    change = amount(cpa - base) if cpa is not None and base is not None else "n/a"
    return result, {"CPA change": change}


if __name__ == "__main__":
    run(
        "google-ads-audit",
        "Google Ads campaign audit",
        "campaign",
        ["clicks", "impressions"],
        {},
        analyze,
    )
