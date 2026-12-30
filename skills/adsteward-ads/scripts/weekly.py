"""Review daily data or paired exports at two levels without double counting spend."""

import argparse
import csv
import os
import tempfile
from copy import copy
from datetime import date, timedelta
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
    pct,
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


def google_cost_split(row):
    """Change click price first, then outcomes per click, using unrounded inputs."""
    current, prior = row.item, row.before
    if not prior or prior.unstable or current.unstable:
        return None
    if not all((current.cpa, prior.cpa, current.cvr, prior.cvr)):
        return None
    at_old_rate = (current.spend / current.clicks) / prior.cvr
    price = at_old_rate - prior.cpa
    rate = current.cpa - at_old_rate
    return price, rate


def google_check(row):
    split = google_cost_split(row)
    if not split or min(row.item.conversions, row.before.conversions) < 10:
        return row.action
    price, rate = split
    if price + rate <= 0:
        return row.action
    if rate > price:
        return "Match tracked events to business records by device. If both fell, check landing pages and traffic mix."
    return "Compare click costs within the same queries and devices. Check competition and bids if the increase persists."


def first_checks(args, now, old, rows, creative_checks=None):
    """Rank once per campaign or ad set so child spend never enters twice."""
    lines = ["## What to check first"]
    if not args.mature:
        hold = (
            "Verify the event, attribution setting and conversion delay before acting."
        )
        if args.lag is not None and args.lag < (date.max - args.end).days:
            ready = args.end + timedelta(days=args.lag + 1)
            hold += (
                f" Earliest mature export for this period is {ready} in account time."
            )
        lines.append(hold)
    if now.keys() != old.keys():
        lines.append(
            "Match both exports to delivery and change history. Verify the new and absent rows before ranking spend."
        )
    if len(lines) > 1:
        return lines

    candidates = []
    for row in rows:
        item = row.item
        gap = item.spend - args.cpa * item.conversions if args.cpa else 0
        contribution = row.extra.get("CPA contribution") or 0
        adverse = args.cpa is None and contribution > 0
        flagged = row.priority == 1 or row.decision in ("Rank pressure", "Hold")
        if gap <= 0 and not (adverse or flagged):
            continue
        if gap > 0:
            reason = f"{amount(gap)} above target cost"
        elif adverse:
            reason = f"{contribution:+,.2f} to blended CPA"
        else:
            reason = row.decision
        action = row.action
        if row.decision == "Link CTR pressure" and creative_checks:
            action = creative_checks.get(
                identity(item.fields, "group", "group")[0], action
            )
        elif row.decision == "Stable or lower CPA" and gap > 0:
            action = "CPA still misses the target. Check placement mix and post-click losses."
        elif row.decision == "Rank pressure":
            rank = pct(row.extra["Lost rank"])
            budget = pct(row.extra["Lost budget"])
            action = f"Lost Search impression share to rank {rank}, to budget {budget}. {row.action}"
        elif row.decision == "Trace zero events":
            action = f"{count(item.clicks)} clicks. {row.action}"
        elif row.decision in ("Above target", "Monitor"):
            action = google_check(row)
        line = (
            f"{label(item)} · {reason}. Spend {amount(item.spend)} · "
            f"outcomes {count(item.conversions)}. {action}"
        )
        candidates.append((max(0, gap), contribution, item.spend, line))

    if not candidates:
        return [
            *lines,
            "No priority issue surfaced in the supplied data. Recheck after the next mature period.",
        ]
    if args.cpa:
        spend, events, _ = overview(now.values())
        net = spend - args.cpa * events
        lines.append(
            f"Target CPA {amount(args.cpa)} {args.currency}. Spend minus target × outcomes across all included rows "
            f"is {net:+,.2f}. Individual gaps measure exposure before offsets."
        )
    ranked = sorted(candidates, reverse=True)[:3]
    for index, (_, _, _, line) in enumerate(ranked, 1):
        lines.append(f"{index}. {line}")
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
    lines = first_checks(args, now, old, rows)
    lines.append("## Where CPA moved")
    effects = [row for row in rows if row.extra["CPA contribution"] is not None]
    effects.sort(key=lambda row: row.extra["CPA contribution"], reverse=True)
    if effects and effects[0].extra["CPA contribution"] > 0:
        row = effects[0]
        detail = f"Largest upward contribution from {label(row.item)}. {row.evidence}"
        split = google_cost_split(row)
        if split:
            price, rate = split
            detail += f" CPA change from click cost {price:+,.2f}, then outcomes per click {rate:+,.2f}."
        lines.append(f"{detail} {row.action}")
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
    eligible_groups = {
        identity(row.item.fields, "group", "group")[0]
        for row in funnel
        if row.decision == "Link CTR pressure"
    }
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
    checks = {}
    for child in creatives:
        by_group.setdefault(child.item.scope, []).append(child)
        if child.decision == "Shared decline":
            checks[child.item.scope] = (
                "Several ads declined together. Check reach and placement mix before replacing any ad."
            )
        elif child.decision == "Test a new hook":
            checks[child.item.scope] = (
                f"Compare {label(child.item)} with a stable peer within placements before testing one opening."
            )
        elif child.decision in ("Verify peers", "Watch CPA"):
            checks[child.item.scope] = child.action
    lines = first_checks(args, now, old, funnel, checks)
    lines.append("## Ad set drivers and creative decisions")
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
        context = []
        if args.daily:
            args.out.mkdir()
            history = [ad_sets(ads) for ads in args.weeks] if args.meta else args.weeks
            context, on_target_groups = summarize(args, history)
        lines.extend(
            meta_week(args, now, old, on_target_groups)
            if args.meta
            else google_week(args, now, old)
        )
        lines.extend(context)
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
