from collections import Counter

from shared import Finding, amount, common_hold, pct, relative, run


def signal(x, b):
    if not b or not b.ctr or b.unstable or x.unstable:
        return None
    if min(b.impressions, x.impressions) < 1000 or b.clicks < 20:
        return None
    return relative(x.ctr, b.ctr)


def analyze(now, old, args, *, eligible_groups=None, on_target_groups=None):
    args.notes.append(
        "A relative link CTR loss of at least 20% opens a check. Require 1,000 impressions in each window, 20 prior link clicks and 10 events per period for a test. A 20% CPA increase is the second signal. These are triage choices, not universal thresholds."
    )
    args.notes.append(
        "Frequency is the per-ad figure from a whole-window export. Daily frequency is never summed or averaged. Compare placements before attributing any change to creative."
    )
    changes = {k: signal(x, old.get(k)) for k, x in now.items()}
    drops = Counter(
        now[k].scope for k, v in changes.items() if v is not None and v <= -0.2 + 1e-9
    )
    changed_groups = {key[:-1] for key in now.keys() ^ old.keys()}
    peers = {
        now[key].scope
        for key, change in changes.items()
        if change is not None
        and change > -0.2 + 1e-9
        and now[key].spend > 0
        and old[key].spend > 0
    }
    args.notes.append(
        "A test needs the same ad roster and a comparable peer without a CTR flag in the same ad set."
    )
    if eligible_groups is not None:
        args.notes.append(
            "Weekly tests also require an ad-set CPA increase led by link CTR."
        )
    rows = []
    for key, x in now.items():
        b = old.get(key)
        fall = changes[key]
        delta = relative(x.cpa, b.cpa) if b else None
        freq = x.fields.get("freq")
        count = drops[x.scope]
        proof = f"Link CTR {pct(b.ctr if b else None)} → {pct(x.ctr)}. CPA {amount(b.cpa if b else None)} → {amount(x.cpa)}. Frequency {amount(freq)}."
        if common_hold(x, args):
            d, a, p = "Hold", common_hold(x, args), 2
        elif fall is None:
            d, a, p = (
                "Thin baseline",
                "Collect comparable delivery before judging a hook.",
                2,
            )
        elif fall > -0.2 + 1e-9:
            d, a, p = (
                "No CTR flag",
                "Track downstream conversion quality separately.",
                3,
            )
        elif count >= 2:
            d, a, p = (
                "Shared decline",
                f"{count} ads declined together. Check ad-set reach, CPM and placement shifts first.",
                1,
            )
        elif min(x.conversions, b.conversions) < 10 or delta is None:
            d, a, p = (
                "Low volume",
                "Check tracking and collect more events. Keep the control.",
                2,
            )
        elif delta < 0.2 - 1e-9:
            d, a, p = (
                "Efficiency held",
                "Keep the control. Lower click rate alone does not justify a refresh.",
                3,
            )
        elif x.scope in changed_groups or x.scope not in peers:
            d, a, p = (
                "Verify peers",
                "Reconcile the ad roster and find a comparable peer with stable link CTR before testing.",
                2,
            )
        elif eligible_groups is not None and x.scope not in eligible_groups:
            d, a, p = (
                "Verify peers",
                "Check whether link CTR drove the ad-set CPA increase before testing.",
                2,
            )
        elif on_target_groups and x.scope in on_target_groups:
            d, a, p = (
                "Watch CPA",
                f"Ad-set CPA meets target. {on_target_groups[x.scope]}. Recheck peer CTR and CPA after another mature week.",
                2,
            )
        else:
            d, a, p = (
                "Test a new hook",
                "Check placements, then vary the opening only. Keep the original as control and compare mature CPA.",
                1,
            )
        rows.append(
            Finding(
                x,
                d,
                proof,
                a,
                p,
                b,
                {
                    "CTR change": fall,
                    "CPA change": delta,
                    "Frequency": freq,
                    "Flagged peers incl. self": count,
                },
            )
        )
    return rows, {"Hook tests": sum(r.decision == "Test a new hook" for r in rows)}


if __name__ == "__main__":
    run(
        "meta-creative-fatigue",
        "Meta creative fatigue review",
        "ad",
        ["clicks", "impressions"],
        {},
        analyze,
    )
