from shared import Finding, Stats, amount, clean, common_hold, money_screen, run


def analyze(now, old, args):
    args.notes.append(
        "Review one Merchant Center, feed label and country per report. Require a purchase-only goal. A reporting gap is different from zero sales. A stall requires at least five prior orders at or below target CPA and adverse zero-order evidence. With fewer than a quarter of prior clicks and weak evidence, investigate delivery first."
    )
    args.notes.append(
        "For zero purchases, the 95% one-sided upper click-to-sale rate assumes independent clicks and at most one purchase per click. Use as a screen only. Compare stock, variants, price and product eligibility before advertising changes."
    )
    findings = []
    for key, x in now.items():
        b = old.get(key)
        screen = money_screen(x, args)
        prior = (
            f"Previous {b.conversions:g} orders at CPA {amount(b.cpa)}. "
            if b
            else "No matching prior SKU. "
        )
        proof = prior + (
            screen[1]
            if screen
            else f"Now {x.conversions:g} orders on {x.clicks:g} clicks."
        )
        stock = clean(x.fields.get("inventory", "")).replace("-", " ")
        if stock in ("out of stock", "unavailable", "disapproved", "mixed"):
            d, a, p = (
                "Check availability",
                "Inspect Merchant Center eligibility and stock before bids.",
                1,
            )
        elif (
            b
            and b.conversions >= 5
            and b.clicks
            and not x.conversions
            and x.clicks < b.clicks * 0.25
            and not (screen and screen[0])
        ):
            d, a, p = (
                "Delivery drop",
                f"Clicks fell from {b.clicks:g} to {x.clicks:g}. Check feed eligibility, coverage and demand.",
                1,
            )
        elif common_hold(x, args):
            d, a, p = "Hold", common_hold(x, args), 2
        elif not x.clicks:
            d, a, p = (
                "Check attribution",
                "Review non-click attribution and feed coverage.",
                2,
            )
        elif x.conversions:
            if args.cpa and x.cpa > args.cpa:
                d, a, p = (
                    "Costly sales",
                    "Check margin, returns and product mix by campaign.",
                    2,
                )
            else:
                d, a, p = "Selling", "Compare net margin before increasing exposure.", 3
        elif (
            b
            and b.conversions >= 5
            and b.spend
            and not b.unstable
            and args.cpa
            and b.cpa <= args.cpa
            and screen
            and screen[0]
        ):
            d, a, p = (
                "Past seller stalled",
                "Check stock, price, disapprovals and tracking before exclusions.",
                1,
            )
        elif screen and screen[0]:
            d, a, p = (
                "Costly zero",
                "Check query relevance and margin by variant. Verify the purchase action.",
                1,
            )
        else:
            d, a, p = (
                "Collect evidence",
                "Confirm target CPA and wait for enough purchase opportunities.",
                2,
            )
        findings.append(Finding(x, d, proof, a, p, b))
    for key in old.keys() - now.keys():
        b = old[key]
        if b.conversions:
            placeholder = Stats(
                b.name, b.scope, {}, value=None, clicks=None, impressions=None
            )
            findings.append(
                Finding(
                    placeholder,
                    "Missing now",
                    f"Previously {b.conversions:g} orders. Current row absent.",
                    "Reconcile feed ID, inventory and export filters.",
                    2,
                    b,
                    {"Current data": "Absent"},
                )
            )
    return findings, {
        "Stalled sellers": sum(f.decision == "Past seller stalled" for f in findings)
    }


if __name__ == "__main__":
    run("pmax-product-audit", "PMax product audit", "sku", ["clicks"], {}, analyze)
