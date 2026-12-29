"""Review daily data or paired exports at two levels without double counting spend."""

import argparse
import csv
import os
import tempfile
from copy import copy
from functools import partial
from pathlib import Path

import creative_fatigue
import google_campaigns
import meta_funnel
import scaling
from shared import (
    Stats,
    amount,
    count,
    date_range,
    identity,
    load_review,
    overview,
    period,
    write_review,
)
from weekly_history import inline, summarize


def label(item):
    return inline(item.name)


def section(args, folder, kind, title, now, old, analyze):
    config = copy(args)
    config.notes = list(args.notes)
    config.kind = kind
    config.title = title
    config.out = args.out / folder
    if args.daily:
        config.comparison = args.current
    rows, _ = write_review(config, now, old, analyze)
    return rows


def header(args, now, old):
    spend, events, cpa = overview(now.values())
    prior = overview(old.values())[2]
    change = f"{cpa - prior:+,.2f}" if cpa is not None and prior is not None else "n/a"
    title = "Meta ads" if args.meta else "Google campaigns"
    basis = inline(next(iter(args.scopes["events header"])))
    lines = [
        f"# {title} | {date_range(*period(args))}",
        f"{'Synthetic sample' if args.demo else 'Local exports'} · {args.currency} · {args.context}",
        f"Spend {amount(spend)} · {count(events)} {basis} · CPA {amount(prior)} → {amount(cpa)} ({change}).",
        f"Baseline {date_range(*period(args, True))}. Each level covers the same spend.",
    ]
    if not args.mature:
        lines.append(
            "**Hold changes.** Verify attribution and wait for a complete conversion window."
        )
    if old.keys() != now.keys():
        lines.append(
            f"Scope changed. {len(now.keys() - old.keys())} new and {len(old.keys() - now.keys())} "
            "absent entities. Reconcile filters and migrations before acting."
        )
    return lines


def budget_holds(rows):
    # Exclude conflicting candidates before rationing the pool.
    holds = {}
    for row in rows:
        item, prior = row.item, row.before
        if not item.rows:
            continue
        key, _ = identity(item.fields, "campaign", "campaign")
        if row.decision in (
            "Rank pressure",
            "Above target",
            "Trace zero events",
            "Hold",
        ):
            holds[key] = row.action
        elif (
            prior
            and prior.fields.get("budget") is not None
            and prior.fields["budget"] != item.fields.get("budget")
        ):
            holds[key] = "Confirm the changed daily budget and its effective date."
    return holds


def google_week(args, now, old):
    rows = section(
        args,
        "campaigns",
        "google-ads-audit",
        "Google Ads campaign audit",
        now,
        old,
        google_campaigns.analyze,
    )
    lines = ["## Where CPA moved"]
    effects = [row for row in rows if row.extra["CPA contribution"] is not None]
    effects.sort(key=lambda row: row.extra["CPA contribution"], reverse=True)
    if effects and effects[0].extra["CPA contribution"] > 0:
        row = effects[0]
        lines.append(
            f"Investigate {label(row.item)} first. {row.evidence} {row.action}"
        )
    else:
        lines.append(
            "No positive campaign contribution established. Check comparable volume and tracking."
        )
    if effects and effects[-1].extra["CPA contribution"] < 0:
        offset = effects[-1]
        lines.append(
            f"Largest offset: {label(offset.item)} {offset.extra['CPA contribution']:+,.2f} to blended CPA."
        )
    zeros = [row for row in rows if row.decision == "Trace zero events"]
    if zeros:
        lines.append(
            f"Zero-event check: {label(zeros[0].item)}. {zeros[0].evidence} {zeros[0].action}"
        )
    lines += ["[Campaign evidence](campaigns/report.html)", "## Budget decision"]
    if args.daily:
        lines.append(
            "Use whole-window campaign reports for a budget test. Recheck lost share, budget owner, purchase value and recent edits."
        )
        return lines
    if not args.mature or args.roas is None:
        lines.append(
            "Hold. A purchase budget test needs mature tracking, a ROAS floor and an approved extra daily limit."
        )
        return lines
    if now.keys() != old.keys():
        lines.append(
            "Hold. Reconcile the changed campaign list before allocating the daily pool."
        )
        return lines
    event = next(iter(args.scopes["events header"]))
    if event not in ("purchases", "website purchases", "购买次数", "网站购物次数"):
        lines.append("Hold. Use an explicit Purchases column for the budget model.")
        return lines
    if any(x.value is None for x in [*now.values(), *old.values()]):
        lines.append(
            "Hold. Reconcile purchase value for every campaign in both periods."
        )
        return lines
    holds = budget_holds(rows)
    budget = section(
        args,
        "budget",
        "ads-scaling-advisor",
        "Campaign budget scenarios",
        now,
        old,
        partial(scaling.analyze, review_holds=holds),
    )
    extra = sum(row.extra["Extra per day"] for row in budget)
    lines.append(
        f"Modeled extra per day {amount(extra)} of {amount(args.headroom)}. Unused {amount(args.headroom - extra)}."
    )
    for row in budget[:5]:
        if row.decision == "Capped test":
            lines.append(
                f"- {label(row.item)}: {row.evidence} Check incremental demand and overlap before testing."
            )
        else:
            lines.append(f"- {label(row.item)}: {row.decision}. {row.action}")
    if len(budget) > 5:
        lines.append(
            f"Showing five of {len(budget)} campaigns. See the budget evidence for every allocation."
        )
    if extra:
        lines.append(
            f"After {args.days} complete days plus {args.lag} days of lag, reverse a test if ROAS falls below "
            f"{args.roas:g}×"
            + (f" or CPA exceeds {amount(args.cpa)}" if args.cpa else "")
            + "."
        )
    lines.append("[Budget evidence](budget/report.html)")
    return lines


def ad_sets(ads):
    groups = {}
    for ad in ads.values():
        key, name = identity(ad.fields, "group", "group")
        if key not in groups:
            groups[key] = Stats(
                name,
                key[:-1],
                {
                    k: ad.fields[k]
                    for k in ("campaign", "campaign_id", "group", "group_id")
                    if k in ad.fields
                },
            )
        group = groups[key]
        group.spend += ad.spend
        group.conversions += ad.conversions
        group.impressions += ad.impressions
        group.clicks += ad.clicks
        group.value = None
        group.rows.extend(ad.rows)
        if ad.unstable and ad.spend:
            group.fields["status"] = "mixed"
    return groups


def meta_week(args, now, old, on_target_groups):
    groups = ad_sets(now)
    prior = ad_sets(old)
    args.notes.append(
        "Ad sets reconstructed from the supplied ads. Reconcile filters with Ads Manager. Frequency stays at ad level."
    )
    funnel = section(
        args,
        "ad-sets",
        "meta-ads-audit",
        "Meta Ads funnel audit",
        groups,
        prior,
        meta_funnel.analyze,
    )
    changed_groups = {key[:-1] for key in now.keys() ^ old.keys()}
    eligible_groups = {
        identity(row.item.fields, "group", "group")[0]
        for row in funnel
        if row.decision == "Link CTR pressure"
    } - changed_groups
    creatives = section(
        args,
        "creatives",
        "meta-creative-fatigue",
        "Meta creative fatigue review",
        now,
        old,
        partial(
            creative_fatigue.analyze,
            eligible_groups=eligible_groups,
            on_target_groups=on_target_groups,
        ),
    )
    by_group = {}
    for row in creatives:
        by_group.setdefault(row.item.scope, []).append(row)
    lines = ["## Ad set drivers and creative decisions"]
    for parent in funnel[:5]:
        key, _ = identity(parent.item.fields, "group", "group")
        children = by_group[key]
        lines.append(f"### {label(parent.item)}")
        lines.append(f"{parent.decision}. {parent.evidence} {parent.action}")
        shared = [r for r in children if r.decision == "Shared decline"]
        tests = [r for r in children if r.decision == "Test a new hook"]
        pending = [r for r in children if r.decision == "Verify peers"]
        watch = [r for r in children if r.decision == "Watch CPA"]
        if shared:
            names = ", ".join(label(r.item) for r in shared[:3])
            lines.append(
                f"Hold individual refreshes. {names} declined together. Compare placement mix, reach and CPM first."
            )
        elif tests:
            test = tests[0]
            lines.append(
                f"Test the opening of {label(test.item)} after checking placement mix. "
                f"{test.evidence} Keep the original as control and compare mature CPA at equal exposure."
            )
        elif watch:
            lines.append(
                f"Hold the hook test for {label(watch[0].item)}. {watch[0].action}"
            )
        elif pending:
            lines.append(
                f"Hold the hook test for {label(pending[0].item)}. {pending[0].action}"
            )
        else:
            lines.append("No isolated hook test supported by this export.")
    if len(funnel) > 5:
        lines.append(
            f"Showing five of {len(funnel)} ad sets. Review all ad sets in the linked evidence."
        )
    lines.append(
        "Budget not modeled at ad level. Request campaign budgets, ownership, purchase value and recent edits before scaling."
    )
    lines.append(
        "[Ad set evidence](ad-sets/report.html) · [Ad evidence](creatives/report.html)"
    )
    return lines


def publish(args, now, old):
    if not old:
        raise ValueError(
            "Use --daily for one daily export or --previous for the preceding equal-length window."
        )
    platform = next(iter(args.scopes["platform"]), "").lower()
    valid = (
        ("meta", "meta ads", "facebook", "facebook ads")
        if args.meta
        else ("google", "google ads")
    )
    if platform and platform not in valid:
        raise ValueError("Verify the platform column and the weekly review selected.")
    if not args.meta and any(
        key in x.fields
        for x in [*now.values(), *old.values()]
        for key in ("ad", "ad_id", "group", "group_id", "term", "sku")
    ):
        raise ValueError(
            "Provide campaign-level Google exports without lower-level dimensions."
        )
    target = args.out
    if target.exists():
        raise ValueError("Choose a new --out folder.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        args.out = Path(work) / "review"
        lines = header(args, now, old)
        on_target_groups = {}
        if args.daily:
            args.out.mkdir()
            history = [ad_sets(ads) for ads in args.weeks] if args.meta else args.weeks
            context, on_target_groups = summarize(args, history)
            lines.extend(context)
        lines.extend(
            meta_week(args, now, old, on_target_groups)
            if args.meta
            else google_week(args, now, old)
        )
        (args.out / "weekly.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
        os.rename(args.out, target)
    print("Saved", target / "weekly.md")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("platform", choices=["google", "meta"])
    cli.add_argument("options", nargs=argparse.REMAINDER)
    command = cli.parse_args()
    common = ["clicks", "impressions"]
    if command.platform == "google":
        inputs = load_review(
            "weekly-google",
            "Weekly Google review",
            "campaign",
            common,
            {"roas": 4, "headroom": 35},
            command.options,
        )
    else:
        inputs = load_review(
            "weekly-meta",
            "Weekly Meta review",
            "ad",
            common,
            {},
            command.options,
        )
    try:
        publish(*inputs)
    except (ValueError, OSError, csv.Error, OverflowError) as exc:
        cli.error(str(exc))
