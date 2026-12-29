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
        elif delta >= 0.2 - 1e-9:
            d, a, p = (
                "Test a new hook",
                "Check placements, then vary the opening only. Keep the original as control and compare mature CPA.",
                1,
            )
        else:
            d, a, p = (
                "Efficiency held",
                "Keep the control. Lower click rate alone does not justify a refresh.",
                3,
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
    if eligible_groups is not None:
        args.notes.append(
            "Weekly tests require an unchanged ad roster, an ad-set CPA increase led by link CTR and a comparable peer without a CTR flag."
        )
        peers = {row.item.scope for row in rows if row.decision == "No CTR flag"}
        supported = peers & eligible_groups
        for row in rows:
            if row.decision == "Test a new hook" and row.item.scope not in supported:
                row.decision = "Verify peers"
                row.action = "Check the ad-set driver, roster changes and comparable peers before testing."
                row.priority = 2
            elif (
                row.decision == "Test a new hook"
                and on_target_groups
                and row.item.scope in on_target_groups
            ):
                row.decision = "Watch CPA"
                band = on_target_groups[row.item.scope]
                row.action = f"Ad-set CPA meets target. {band}. Recheck peer CTR and CPA after another mature week."
                row.priority = 2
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
