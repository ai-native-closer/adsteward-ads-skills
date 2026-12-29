"""Estimate paid-order contribution and a bounded Google / Meta budget test."""

import argparse
import csv
import os
import tempfile
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

from economics import CENT, CHANNELS, TOTAL, ZERO, day, money, reconcile
from shared import ASSETS, amount, divide


def mature(args, window):
    return (
        args.as_of is not None
        and args.lag is not None
        and (args.as_of - window.end).days > args.lag
    )


def scope_hold(args, windows):
    if not args.verified:
        return "Verify paid-order coverage, cost basis, attribution, comparable campaigns and budget ownership."
    if not mature(args, windows[-1]):
        return "Wait for the complete conversion and refund window. Check --as-of and --lag."
    if len(windows) < 2:
        return "Supply a preceding period to test repeatability."
    prior, current = windows[-2:]
    if (
        prior.days != current.days
        or current.days < 7
        or (current.start - prior.end).days != 1
    ):
        return "Use two adjacent equal periods of at least seven days."
    if prior.unknown.orders or current.unknown.orders:
        return (
            "Resolve missing or conflicting store ownership before comparing channels."
        )
    if any(
        w.has_claim_column and w.with_claims < w.total.orders for w in (prior, current)
    ):
        return "Reconcile incomplete claim coverage in both periods before testing."
    return None


def candidate(periods, step):
    prior, current = periods
    budget = current.budget
    if not budget or budget != prior.budget:
        return ZERO, ZERO, "Verify a stable daily budget across both periods."
    if current.floor is None or current.ceiling is None:
        return ZERO, ZERO, "Supply an authorized minimum and maximum daily budget."
    if not current.floor <= budget <= current.ceiling:
        return ZERO, ZERO, "Check the current budget against its permitted bounds."
    if any(x.retained < 10 or not x.spend for x in periods):
        return (
            ZERO,
            ZERO,
            "Need spend and ten orders with remaining revenue in each period.",
        )

    limit = (budget * step / 100).quantize(CENT, rounding=ROUND_DOWN)
    if all(x.after_ads + x.upside < 0 for x in periods):
        return (
            -min(limit, budget - current.floor),
            ZERO,
            "Loss in both periods under the most favorable supplied credit.",
        )
    if not all(x.after_ads > 0 for x in periods):
        return ZERO, ZERO, "Mixed results or a loss that depends on overlap credit."
    if any(x.before_ads - x.largest <= x.spend for x in periods):
        return ZERO, ZERO, "Removing one large order erases the contribution surplus."
    stressed = min(
        (x.before_ads + x.downside) * Decimal("0.80") / x.spend for x in periods
    )
    if stressed <= 1:
        return (
            ZERO,
            ZERO,
            "The downside case with a 20% contribution haircut leaves too little margin.",
        )
    return (
        min(limit, current.ceiling - budget),
        stressed,
        "Both periods cover spend in the downside case with a 20% haircut.",
    )


def allocate(args, windows):
    requested = args.shift if args.shift is not None else args.extra
    changes = dict.fromkeys(CHANNELS, ZERO)
    if not requested:
        return changes, [
            "Profit review only. Specify a positive daily limit to model a test."
        ]
    hold = scope_hold(args, windows)
    if hold:
        return changes, ["Hold. " + hold]
    reasons = []
    increases = []
    decreases = []
    for name in CHANNELS:
        periods = [w.channels[name] for w in windows[-2:]]
        room, score, reason = candidate(periods, args.step)
        if room and any(
            x.spend < x.budget * w.days * Decimal("0.90")
            for x, w in zip(periods, windows[-2:])
        ):
            room, reason = (
                ZERO,
                "Spending below 90% of the daily setting. Check demand and delivery.",
            )
        if room < 0 and args.extra is not None:
            room = ZERO
        reasons.append(f"- {name} — {reason} Eligible daily change {room:+.2f}.")
        if room > 0:
            increases.append((score, name, room))
        elif room < 0:
            decreases.append((name, -room))

    if args.shift is not None:
        if increases and decreases:
            _, receiver, room = increases[0]
            donor, available = decreases[0]
            shift = min(requested, room, available)
            changes[donor] = -shift
            changes[receiver] = shift
        else:
            reasons.append(
                "A fixed-budget transfer requires both an eligible reduction and an eligible increase."
            )
    else:
        remaining = requested
        for _, name, room in sorted(increases, reverse=True):
            changes[name] = min(room, remaining)
            remaining -= changes[name]
    return changes, reasons


def ratio(value):
    return round(value, 6) if value is not None else None


def write_evidence(folder, currency, windows, changes):
    with (folder / "profit.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        headers = [
            "Start",
            "End",
            "Currency",
            "Scope",
            "Spend",
            "Platform revenue",
            "Platform ROAS",
            "Unique orders",
            "Orders with remaining revenue",
            "Sales",
            "Refunds",
            "Net sales",
            "COGS",
            "Other costs",
            "Gross margin fraction",
            "Contribution before ads",
            "Contribution after ads",
            "Net sales ROAS",
            "Break-even net ROAS",
            "Cost per placed order",
            "Break-even cost per placed order",
            "Low after ads across known overlap assignments",
            "High after ads across known overlap assignments",
            "Repeated rows",
            "Orders claimed by both",
            "Unassigned orders",
            "Orders with claim labels",
        ]
        writer.writerow(headers)
        for window in windows:
            for name, row in [(TOTAL, window.total), *window.channels.items()]:
                combined = name == TOTAL
                base = [
                    window.start,
                    window.end,
                    currency,
                    name,
                    row.spend,
                    row.reported,
                    ratio(row.reported_roas),
                ]
                if window.unknown.orders and not combined:
                    # No valid channel profit can be inferred from an incomplete allocation.
                    writer.writerow(base + [None] * (len(headers) - len(base)))
                    continue
                writer.writerow(
                    base
                    + [
                        row.orders,
                        row.retained,
                        row.sales,
                        row.refunds,
                        row.net,
                        row.cogs,
                        row.other,
                        ratio(divide(row.net - row.cogs, row.net)),
                        row.before_ads,
                        row.after_ads,
                        ratio(divide(row.net, row.spend)),
                        ratio(row.break_even_roas),
                        ratio(divide(row.spend, row.orders)),
                        ratio(row.break_even_cost),
                        row.after_ads + row.downside
                        if window.has_claim_column
                        else None,
                        row.after_ads + row.upside if window.has_claim_column else None,
                        window.repeats if combined else None,
                        window.overlap
                        if combined and window.has_claim_column
                        else None,
                        window.unknown.orders if combined else None,
                        window.with_claims if combined else None,
                    ]
                )

    with (folder / "budget.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Channel",
                "Currency",
                "Daily budget",
                "Min daily",
                "Max daily",
                "Change",
                "Test daily budget",
            ]
        )
        for name, delta in changes.items():
            row = windows[-1].channels[name]
            test = row.budget + delta if row.budget is not None else None
            writer.writerow(
                [name, currency, row.budget, row.floor, row.ceiling, delta, test]
            )


def report(args, currency, windows, changes, reasons):
    current = windows[-1]
    total = current.total
    requested = args.shift if args.shift is not None else args.extra
    moved = sum(max(ZERO, value) for value in changes.values())
    action = "Reallocate" if args.shift is not None else "Add"
    lines = [
        f"# Google and Meta | {current.start} to {current.end} · {currency}",
        ("Synthetic example" if args.demo else "Local exports")
        + " · Read-only scenario",
    ]
    if moved:
        lines.append(
            f"**{action} {amount(moved)}/day as a test.** Requested ceiling {amount(requested)}/day. Unused {amount(requested - moved)}/day."
        )
    elif requested:
        lines.append(f"**Hold both budgets.** Unused daily limit {amount(requested)}.")
    lines += [
        f"**Contribution after ads {amount(total.after_ads)}.** Sales {amount(total.sales)} − refunds {amount(total.refunds)} − product cost {amount(total.cogs)} − other variable costs {amount(total.other)} − spend {amount(total.spend)}.",
        f"{total.orders} unique paid orders from {total.orders + current.repeats} rows. {current.unknown.orders} without a single store owner.",
        "Contribution excludes fixed overhead and income taxes. Store orders determine sales. Channel claims can overlap.",
    ]
    if current.has_claim_column:
        for window in reversed(windows[-2:]):
            lines.append(
                f"Period ending {window.end} · claims supplied for {window.with_claims} of {window.total.orders} orders. {window.overlap} claimed by both channels."
            )
    else:
        lines.append(
            "Store credit only. Platform overlap is unknown. The scenario depends on the store attribution rule."
        )
    if len(windows) >= 2:
        prior = windows[-2]
        lines.append(
            f"Prior period {prior.start} to {prior.end} · contribution after ads {amount(prior.total.after_ads)}."
        )
    if not args.verified or not mature(args, current):
        lines.append(
            "**Provisional.** Verify reporting scope and allow for late orders, refunds and costs."
        )
    if current.unknown.orders:
        lines.append(
            "Channel contribution withheld. Reconcile the unresolved store orders before assigning credit."
        )
    else:
        lines.append("## Channel economics")
        for name in CHANNELS:
            x = current.channels[name]
            detail = (
                f"**{name}** · reported ROAS {amount(x.reported_roas)} · net sales ROAS {amount(divide(x.net, x.spend))} · break-even net ROAS {amount(x.break_even_roas)}. "
                f"Net sales {amount(x.net)} less product cost {amount(x.cogs)}, other costs {amount(x.other)} and ad spend {amount(x.spend)}. "
                f"Cost per placed order {amount(divide(x.spend, x.orders))} vs break-even {amount(x.break_even_cost)}. "
                f"Contribution after ads {amount(x.after_ads)}."
            )
            if current.has_claim_column:
                detail += f" Range across known shared-order assignments {amount(x.after_ads + x.downside)} to {amount(x.after_ads + x.upside)}."
            lines.append(detail)
    lines.append("## Daily budget review")
    if requested:
        lines.append(
            f"Maximum change per channel {args.step}% of its daily setting, subject to the authorized bounds."
        )
    lines.extend(reasons)
    if moved:
        for name in CHANNELS:
            x = current.channels[name]
            if changes[name]:
                lines.append(
                    f"- {name} daily budget {amount(x.budget)} → {amount(x.budget + changes[name])} ({changes[name]:+.2f})."
                )
        if all(x.budget is not None for x in current.channels.values()):
            before = sum(x.budget for x in current.channels.values())
            lines.append(
                f"Combined daily settings {amount(before)} → {amount(before + sum(changes.values()))}."
            )
        if args.shift is not None:
            lines.append(
                "For a transfer at equal spend, the recipient's added pre-ad contribution must exceed the donor's lost contribution."
            )
        else:
            lines.append(
                f"If the full increase spends, the test needs more than {amount(moved * current.days)} in extra pre-ad contribution over {current.days} days."
            )
        lines.append(
            f"Before testing, verify marginal demand, audience overlap, inventory and delivery limits. Keep a comparable control. "
            f"After {current.days} complete test days plus {args.lag} days of lag, restore prior settings if combined contribution after ads fails to improve versus control. Stop earlier at the approved spend limit."
        )
    lines.append("[Profit evidence](profit.csv) · [Budget settings](budget.csv)")
    return "\n\n".join(lines) + "\n"


def run(args):
    currency, windows = reconcile(args.spend, args.orders)
    changes, reasons = allocate(args, windows)
    if args.out.exists():
        raise ValueError("Choose a new --out folder.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        dest = Path(tmp) / "report"
        dest.mkdir()
        write_evidence(dest, currency, windows, changes)
        (dest / "portfolio.md").write_text(
            report(args, currency, windows, changes, reasons), encoding="utf-8"
        )
        os.rename(dest, args.out)
    print("Saved", args.out / "portfolio.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spend", nargs="?", type=Path)
    parser.add_argument("--orders", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--as-of", type=day, help="Account-local export date")
    parser.add_argument(
        "--lag",
        type=int,
        help="Complete days for conversion, refund and cost reporting",
    )
    parser.add_argument(
        "--verified",
        action="store_true",
        help="Scope, ownership, stable campaign constraints, costs and coverage verified",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=10,
        choices=range(1, 21),
        help="Maximum percent change per channel",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--shift", help="Maximum daily transfer at fixed combined budget")
    mode.add_argument("--extra", help="Maximum extra daily budget")
    args = parser.parse_args()
    if args.demo:
        if args.spend or args.orders:
            parser.error("Run --demo separately from your files.")
        args.spend = ASSETS / "portfolio/spend.csv"
        args.orders = ASSETS / "portfolio/orders.csv"
        args.as_of = args.as_of or day("2026-06-15")
        args.lag = 14 if args.lag is None else args.lag
        args.verified = True
        if args.shift is None and args.extra is None:
            args.shift = "20"
    if not args.orders or not args.spend:
        parser.error("Supply a spend file and --orders, or --demo.")
    if args.lag is not None and args.lag < 0:
        parser.error("Use a nonnegative lag.")
    try:
        args.shift = money(args.shift, "shift") if args.shift is not None else None
        args.extra = money(args.extra, "extra") if args.extra is not None else None
        run(args)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, csv.Error):
        parser.error("Check local files, UTF-8 CSV structure and output permissions.")
