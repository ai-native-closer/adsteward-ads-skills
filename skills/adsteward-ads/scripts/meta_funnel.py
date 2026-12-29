from shared import Finding, amount, common_hold, pct, relative, run


def analyze(now, old, args):
    findings = []
    args.notes.append(
        "Bridge at ad-set level in this order: CPM, then link CTR, then events per link click. Each component holds later factors at their earlier values. This is an accounting identity. Platform-attributed events may include view-throughs."
    )
    args.notes.append(
        "Ten events per period is a screening floor. Review placement, audience and attribution mix. Link clicks cannot establish landing-page causality."
    )
    for key, x in now.items():
        b = old.get(key)
        stop = common_hold(x, args)
        evidence = (
            f"CPM {amount(x.cpm)}, link CTR {pct(x.ctr)}, events/click {pct(x.cvr)}."
        )
        extra = {}
        if stop:
            decision, action, p = "Hold", stop, 2
        elif not x.conversions or not x.clicks:
            decision, action, p = (
                "Trace funnel",
                "Check link clicks, pixel, deduplication, purchase event and attribution.",
                1,
            )
        elif not b or not all([b.cpa, b.ctr, b.cvr, x.cpa, x.ctr, x.cvr]):
            decision, action, p = (
                "No bridge",
                "Pull comparable delivery with nonzero spend, clicks and events in both windows.",
                2,
            )
        else:
            auction = x.cpm / 1000 / b.ctr / b.cvr
            traffic = x.cpm / 1000 / x.ctr / b.cvr
            drivers = {
                "CPM": auction - b.cpa,
                "Link CTR": traffic - auction,
                "Events/click": x.cpa - traffic,
            }
            extra = {k + " effect": v for k, v in drivers.items()}
            evidence = (
                f"CPA {amount(b.cpa)} → {amount(x.cpa)}. "
                + ", ".join(f"{k} {v:+.2f}" for k, v in drivers.items())
                + "."
            )
            driver = max(drivers, key=drivers.get)
            checks = {
                "CPM": "Compare CPM within placement and audience before changing creative.",
                "Link CTR": "Compare hooks and placement mix at ad level. Hold offer constant.",
                "Events/click": "Reconcile landing views, tracking and checkout drop-off with store orders.",
            }
            if min(x.conversions, b.conversions) < 10 or b.unstable:
                decision, action, p = (
                    "Weak baseline",
                    "Verify delivery and extend comparable windows before selecting a driver.",
                    2,
                )
            elif x.cpa > b.cpa:
                decision, action, p = driver + " pressure", checks[driver], 1
            else:
                decision, action, p = (
                    "Stable or lower CPA",
                    "Check lead quality and new-customer mix before expanding.",
                    3,
                )
            extra["Relative CPA change"] = relative(x.cpa, b.cpa)
        findings.append(Finding(x, decision, evidence, action, p, b, extra))
    return findings, {"Investigate": sum(f.priority == 1 for f in findings)}


if __name__ == "__main__":
    run(
        "meta-ads-audit",
        "Meta Ads funnel audit",
        "group",
        ["clicks", "impressions"],
        {},
        analyze,
    )
