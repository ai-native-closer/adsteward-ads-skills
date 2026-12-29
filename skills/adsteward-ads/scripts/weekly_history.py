"""Compare account and entity costs against adjacent weeks from one daily export."""

import csv
from datetime import timedelta
from statistics import median

from shared import Stats, amount, overview, pct, relative, safe


def inline(value):
    # Keep exported names inside a single Markdown code span.
    safe_name = " ".join(value.split()).replace("`", "'")
    return f"`{safe_name}`"


def total(week):
    spend, events, _ = overview(week.values())
    return Stats("Account", (), {}, spend=spend, conversions=events)


def compare(series, target):
    """Stop at a gap or thin week. Don't cherry-pick baseline weeks by CPA."""
    current = series[0]
    prior = []
    for item in series[1:]:
        if not item or item.conversions < 10 or not item.spend:
            break
        prior.append(item.cpa)

    position = "Limited history"
    if current.conversions < 10 or not current.spend:
        position = "Limited current volume"
    elif len(prior) >= 6:
        if current.cpa > max(prior):
            position = "Above range"
        elif current.cpa < min(prior):
            position = "Below range"
        else:
            position = "Within range"

    parts = [f"{position}. Current CPA {amount(current.cpa)}."]
    if len(prior) >= 6:
        parts.append(
            f"Prior {len(prior)} weeks {amount(min(prior))}–{amount(max(prior))}, median {amount(median(prior))}."
        )
    else:
        parts.append(
            f"Consecutive usable prior weeks: {len(prior)}. Need at least six for a range."
        )
    if target is not None and current.cpa is not None:
        relation = "above" if current.cpa > target else "at or below"
        parts.append(f"Current CPA is {relation} the {amount(target)} target.")
        if prior:
            missed = sum(value > target for value in prior)
            if len(prior) == 1:
                parts.append(
                    "Last week exceeded target." if missed else "Last week met target."
                )
            else:
                parts.append(f"{missed} of {len(prior)} prior weeks exceeded target.")
    return position, " ".join(parts)


def write_series(writer, args, level, series):
    for index, item in enumerate(series):
        if item is None:
            continue
        end = args.end - timedelta(days=index * 7)
        gap = item.spend - args.cpa * item.conversions if args.cpa is not None else None
        writer.writerow(
            [
                level,
                safe(item.name),
                end - timedelta(days=6),
                end,
                args.currency,
                safe(item.spend),
                safe(item.conversions),
                safe(item.cpa),
                args.cpa,
                safe(gap),
                ", ".join(str(i) for i in sorted(item.rows)),
            ]
        )


def summarize(args, history):
    account = [total(week) for week in history]
    current = account[0]
    position, evidence = compare(account, args.cpa)
    movement = relative(current.cpa, account[1].cpa)
    lines = ["## Weekly CPA context", evidence]
    if args.history_gap:
        lines.append(args.history_gap)
    if movement is not None:
        lines.append(f"Change from last week {pct(movement)}.")
    if not args.mature:
        lines.append(
            "Provisional comparison. Confirm measurement and conversion lag before any test."
        )
    elif current.cpa is None:
        lines.append(
            "No events this week. Reconcile tracking, delivery and conversion delay first."
        )
    elif current.conversions < 10 or not current.spend:
        lines.append(
            "Check volume and reporting before interpreting the account change."
        )
    elif args.cpa is not None and current.cpa > args.cpa:
        lines.append(
            "Review the target miss even if similar costs occurred in earlier weeks."
        )
    elif position == "Above range":
        lines.append(
            "Review the highest-cost drivers and check recent edits before changing spend."
        )
    elif position == "Within range":
        lines.append(
            "Check individual campaigns or ad sets before making any account-wide cuts."
        )
    elif position == "Limited history":
        lines.append(
            "Reconcile missing dates or low volume before treating the two-week change as unusual."
        )
    if any(week.keys() != history[0].keys() for week in history[1:]):
        lines.append(
            "The entity mix changed across weeks. Check launches, pauses and export filters."
        )
    level = "Ad set" if args.meta else "Campaign"
    ranked = []
    on_target = {}
    with (args.out / "history.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Level",
                "Entity",
                "Start",
                "End",
                "Currency",
                "Spend",
                "Events",
                "CPA",
                "Target CPA",
                "Spend minus target × events",
                "Source rows",
            ]
        )
        write_series(writer, args, "Account", account)
        for key in sorted(set().union(*history)):
            series = [week.get(key) for week in history]
            write_series(writer, args, level, series)
            item = series[0]
            if not item or not item.spend:
                continue
            band, detail = compare(series, args.cpa)
            if args.cpa is not None:
                if (
                    item.cpa is not None
                    and item.cpa <= args.cpa
                    and band != "Above range"
                ):
                    on_target[key] = band
                gap = item.spend - args.cpa * item.conversions
            else:
                gap = 0
            if gap > 0 or band == "Above range":
                reason = (
                    f"Spend exceeds target × outcomes by {amount(gap)}."
                    if gap > 0
                    else ""
                )
                ranked.append(
                    (
                        gap,
                        item.spend,
                        f"- {inline(item.name)} {detail} {reason}".rstrip(),
                    )
                )

    if ranked:
        lines.append(f"### {level} checks")
        lines.extend(text for _, _, text in sorted(ranked, reverse=True)[:3])
        if args.cpa is not None:
            lines.append(
                "Target gaps are arithmetic comparisons. Verify margin and event quality before estimating savings."
            )
    lines.append(
        f"[Weekly evidence](history.csv) · {len(history)} complete weeks. Ranges show observed values from weeks with at least ten events and positive spend. Statistical uncertainty remains."
    )
    if args.lag is not None:
        next_end = args.end + timedelta(days=7)
        ready = next_end + timedelta(days=args.lag + 1)
        lines.append(
            f"Next weekly check: export the week ending {next_end} on or after {ready} in account time."
        )
    return lines, on_target
