import math

from shared import Finding, amount, clean, common_hold, divide, pct, run


def gate(x, b, args):
    stop = common_hold(x, args)
    if stop:
        return "Hold", stop
    if not x.fields.get("status") or not b or b.unstable or not b.spend:
        return (
            "Verify baseline",
            "Check prior delivery, status and a stable budget period.",
        )
    if min(x.conversions, b.conversions) < args.min_events:
        return (
            "Small sample",
            "Check order concentration. Collect more purchases before testing.",
        )
    if args.days < 7 or x.fields.get("edit", 0) < args.days:
        return (
            "Recent change",
            "Require at least seven stable days and confirmed edit history.",
        )
    if clean(x.fields.get("ownership", "")) not in (
        "individual",
        "campaign daily",
        "individual daily",
    ):
        return (
            "Check owner",
            "Verify an individual daily budget. Model pooled budgets at their owner.",
        )
    if not x.fields.get("budget") or clean(x.fields.get("limited", "")) not in (
        "yes",
        "true",
        "1",
    ):
        return (
            "Check constraint",
            "Confirm that budget, rather than bids or demand, restricts delivery.",
        )
    if x.spend / args.days < x.fields["budget"] * 0.9:
        return (
            "Underpacing",
            "Check bid limits and inventory before increasing the cap.",
        )
    if min(x.roas, b.roas) < args.roas or (args.cpa and max(x.cpa, b.cpa) > args.cpa):
        return "Below hurdle", "Review margin, CPA and both mature periods."
    if x.roas * 0.8 < args.roas:
        return (
            "Thin buffer",
            "A 20% revenue haircut would miss the target. Verify refunds and incrementality.",
        )
    return (
        "Eligible",
        "Test one change. Recheck after one mature window and revert if the hurdle fails.",
    )


def analyze(now, old, args, *, review_holds=None):
    args.notes.append(
        f"Target {args.roas:g}× ROAS, {args.min_events} events per period, {args.step:g}% step, daily pool {amount(args.headroom)}. Require 90% pacing, confirmed budget pressure and a stable current window of at least seven days."
    )
    args.notes.append(
        "Best lower-of-two ROAS first. A 20% revenue haircut is a scenario, not a forecast. Amounts model daily budget settings. Check platform rounding, overdelivery, attribution and marginal return separately."
    )
    remaining = math.floor(args.headroom * 100 + 1e-8)
    results = []

    def rank(k):
        b = old.get(k)
        return (-min(now[k].roas or 0, b.roas or 0) if b else 0, k)

    for key in sorted(now, key=rank):
        x, b = now[key], old.get(key)
        if review_holds and key in review_holds:
            d, action = "Review first", review_holds[key]
        else:
            d, action = gate(x, b, args)
        cap = x.fields.get("budget")
        step = 0
        proof = f"ROAS {amount(b.roas if b else None)} → {amount(x.roas)}. Pacing {pct(divide(x.spend / args.days, cap))}."
        if d == "Eligible":
            step = min(remaining, math.floor(cap * args.step + 1e-8))
            remaining -= step
            if step:
                d = "Capped test"
                proof += f" Daily {amount(cap)} → {amount(cap + step / 100)}."
            else:
                d, action = "No room", "Wait for more headroom or an affordable step."
        results.append(
            Finding(
                x,
                d,
                proof,
                action,
                1 if step else 2,
                b,
                {
                    "Current daily budget": cap,
                    "Extra per day": step / 100,
                    "Test daily budget": cap + step / 100 if step else None,
                    "Downside ROAS": x.roas * 0.8 if x.roas is not None else None,
                },
            )
        )
    return results, {
        "Extra per day": amount(sum(r.extra["Extra per day"] for r in results))
    }


if __name__ == "__main__":
    run(
        "ads-scaling-advisor",
        "Ad budget scaling review",
        "campaign",
        ["value"],
        {"roas": 4, "headroom": 35},
        analyze,
    )
