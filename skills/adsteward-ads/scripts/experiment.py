"""Plan a recommendation once, then review a paired daily log without editing accounts."""

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from economics import ZERO, day, money, read_table
from experiment_plan import ARMS, GAIN, SETTINGS, Plan, from_report
from shared import ASSETS, amount, clean, divide
from weekly_history import inline


@dataclass(frozen=True)
class Totals:
    spend: Decimal = ZERO
    events: Decimal = ZERO
    value: Decimal = ZERO

    def __add__(self, other):
        return Totals(
            self.spend + other.spend,
            self.events + other.events,
            self.value + other.value,
        )

    @property
    def cpa(self):
        return divide(self.spend, self.events)

    @property
    def roas(self):
        return divide(self.value, self.spend)

    @property
    def contribution(self):
        return self.value - self.spend


def observed(plan, arm, row):
    values = []
    for field in plan.metrics:
        value = row[clean(f"{arm} {field}")]
        if not value:
            return None
        if field == "events" and plan.kind != "portfolio":
            if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?", value):
                raise ValueError(
                    "Use nonnegative event credit with up to six decimal places."
                )
            values.append(Decimal(value))
        elif field == "pre-ad contribution" and value.startswith("-"):
            values.append(-money(value[1:], field))
        else:
            values.append(money(value, field))
    totals = Totals(*values)
    if plan.kind == "portfolio" and totals.events % 1:
        raise ValueError("Use whole, deduplicated store order counts.")
    return totals


def actual_settings(plan, arm, row):
    fields = [row[clean(f"{arm} {key}")] for key in SETTINGS[plan.kind]]
    if not all(fields):
        return None
    return [plan.setting(value) for value in fields]


def daily_log(plan, path, as_of):
    labels = [clean(label) for label in plan.headers]
    start = day(plan.start)
    original = [plan.setting(x) for x in plan.original]
    proposed = [plan.setting(x) for x in plan.proposed]
    seen = set()
    recorded = {}
    daily_spend = {}
    for line, row in read_table(path, labels):
        if row["experiment"] != plan.experiment or row["currency"] != plan.currency:
            raise ValueError(f"Daily row {line}: experiment ID or currency mismatch.")
        date = day(row["date"])
        if not start <= date <= plan.end or date in seen:
            raise ValueError(f"Daily row {line}: duplicate date or outside the plan.")
        seen.add(date)
        if date >= as_of:
            continue
        if row["test spend"]:
            daily_spend[date] = money(row["test spend"], "test spend")
        if not any(row[field] for field in labels[3:]):
            continue
        control, test = (actual_settings(plan, arm, row) for arm in ARMS)
        if control is None or test is None:
            status = "Incomplete"
        elif control != original or test not in (original, proposed):
            status = "Off plan"
        elif test == original:
            status = "Unchanged"
        else:
            status = "Applied"
        recorded[date] = (
            status,
            observed(plan, "Control", row),
            observed(plan, "Test", row),
        )
    return recorded, daily_spend


def score(plan, control, test):
    if not all((control.events, test.events, control.spend, test.spend)):
        return None
    if plan.kind == "portfolio":
        return test.contribution - control.contribution
    if plan.kind == "google":
        return test.events - control.events
    return control.cpa - test.cpa


def breach(plan, test):
    if plan.cpa and test.cpa > Decimal(plan.cpa):
        return "The test exceeded the planned cost per event."
    if plan.roas and test.roas < Decimal(plan.roas):
        return "The test missed the planned ROAS floor."
    return None


def evaluate(plan, recorded, daily_spend, as_of, verified):
    # The first breach still counts on later reviews, even with no further spend.
    limit = Decimal(plan.limit)
    spent = ZERO
    for date, cost in sorted(daily_spend.items()):
        spent += cost
        if spent > limit or (spent == limit and date < plan.end):
            return (
                "Stop",
                f"The test spend limit was reached on {date}. Pause additional test spend and reconcile delivery.",
                None,
            )
    if as_of <= day(plan.start):
        return "Not started", f"The first planned day is {plan.start}.", None
    if not recorded:
        return (
            "Unconfirmed",
            "Check the change history and fill in actual settings and results.",
            None,
        )
    states = {status for status, _, _ in recorded.values()}
    if "Off plan" in states or {"Applied", "Unchanged"} <= states:
        mismatches = sorted(
            date
            for date, (status, _, _) in recorded.items()
            if status in {"Off plan", "Unchanged"}
        )
        dates = ", ".join(str(date) for date in mismatches[:5])
        return (
            "Off plan",
            f"Settings drifted or only part of the change ran. Check change history starting with {dates} and plan a fresh test.",
            None,
        )
    due = min((as_of - day(plan.start)).days, plan.days)
    if states == {"Unchanged"} and len(recorded) == due:
        return (
            "Not implemented",
            "Observed settings match the original on every reported day. Confirm whether the change ran.",
            None,
        )
    for offset in range(due):
        date = day(plan.start) + timedelta(days=offset)
        record = recorded.get(date)
        if not record or record[0] == "Incomplete" or None in record:
            return (
                "Incomplete",
                f"Check settings and totals for {date}. Do not fill gaps with guessed zeros.",
                None,
            )
    if as_of <= plan.end:
        return (
            "Running",
            f"Finish the fixed window through {plan.end}. Monitor only the spend limit.",
            None,
        )
    if as_of < plan.ready:
        return (
            "Wait",
            f"Refresh the same dates on or after {plan.ready} to capture delayed outcomes.",
            None,
        )
    if not verified:
        return (
            "Verify",
            "Verify change history, arm comparability, attribution, late outcomes and the absence of overlapping edits.",
            None,
        )

    pairs = list(recorded.values())
    control = sum((row[1] for row in pairs), Totals())
    test = sum((row[2] for row in pairs), Totals())
    gain = score(plan, control, test)
    if gain is None or min(control.events, test.events) < plan.min_events:
        return (
            "Inconclusive",
            f"Need spend and at least {plan.min_events} mature events in each arm. Retain the control.",
            (control, test, gain),
        )
    problem = breach(plan, test)
    if problem or gain <= 0:
        return (
            "Roll back",
            problem or "The primary metric did not improve against control.",
            (control, test, gain),
        )
    if gain < Decimal(plan.min_gain):
        return (
            "Inconclusive",
            "The gain fell short of the predeclared minimum. Retain the control.",
            (control, test, gain),
        )
    # Recompute from totals to preserve the weighted CPA. Each scenario
    # drops the same date from both arms.
    required = Decimal(plan.min_gain)
    if plan.kind != "meta":
        required = required * (plan.days - 1) / plan.days
    worst = None
    for date, (_, baseline, treatment) in sorted(recorded.items()):
        trimmed_control = subtract(control, baseline)
        trimmed_test = subtract(test, treatment)
        trimmed_gain = score(plan, trimmed_control, trimmed_test)
        problem = breach(plan, trimmed_test) if trimmed_gain is not None else None
        if trimmed_gain is None or trimmed_gain < required or problem:
            return (
                "Inconclusive",
                f"The decision depends on {date}. Without it the gain is {amount(trimmed_gain)} against {amount(required)} required. "
                + (problem + " " if problem else "")
                + "Keep the control and check that day's traffic, tracking and orders.",
                (control, test, gain),
            )
        if worst is None or trimmed_gain < worst:
            worst, removed = trimmed_gain, date
    return (
        "Keep",
        f"The gain survived dropping each date in turn. The smallest remaining gain was {amount(worst)} without {removed}, against {amount(required)} required. Keep the tested setting within the tested scope.",
        (control, test, gain),
    )


def subtract(total, part):
    return Totals(
        total.spend - part.spend, total.events - part.events, total.value - part.value
    )


def metrics(plan, name, totals):
    if plan.kind == "portfolio":
        detail = f"contribution after ads {amount(totals.contribution)}"
    elif plan.kind == "google":
        detail = f"CPA {amount(totals.cpa)}, ROAS {amount(totals.roas)}"
    else:
        detail = f"CPA {amount(totals.cpa)}"
    return f"- {name} · spend {amount(totals.spend)}, events {totals.events}, {detail}."


def readout(plan, daily, as_of, verified, out):
    records, daily_spend = daily_log(plan, daily, as_of)
    due = max(0, min(plan.days, (as_of - day(plan.start)).days))
    spend = sum(daily_spend.values(), ZERO) if daily_spend or not due else None
    state, reason, result = evaluate(plan, records, daily_spend, as_of, verified)
    applied = sum(row[0] == "Applied" for row in records.values())
    lines = [
        f"# {plan.experiment} · {state}",
        f"{'Synthetic example' if plan.sample else 'Local records'} · {plan.currency} · as of {as_of}",
        inline(plan.subject),
        reason,
        f"Planned {plan.start} through {plan.end}. Earliest outcome review {plan.ready}.",
        f"Matched settings on {applied} of {plan.days} planned days. Recorded test spend {amount(spend)} of {plan.limit}.",
        f"Original — {plan.settings_text(plan.original)}. Proposed — {plan.settings_text(plan.proposed)}.",
        plan.guardrails(),
    ]
    gain = None
    if len(daily_spend) < due:
        lines.append(
            f"Test spend available for {len(daily_spend)} of {due} completed days. Check missing spend before assessing the limit."
        )
    if result:
        control, test, gain = result
        lines.extend(
            [
                metrics(plan, "Control", control),
                metrics(plan, "Test", test),
                f"Observed gain · {GAIN[plan.kind]} {amount(gain)}. Minimum {plan.min_gain}.",
                "This is an operational comparison. The single-day sensitivity check cannot establish statistical significance or causal lift.",
            ]
        )
        if plan.kind == "portfolio" and test.contribution <= 0:
            lines.append(
                "Test contribution after ads did not exceed zero. Review costs and viability before funding another window."
            )
    if state == "Roll back":
        lines.append(
            f"Restore {plan.settings_text(plan.original)} and verify the change in platform history."
        )
    lines.append("Read only. All settings require action by the account owner.")
    (out / "readout.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    with (out / "decision.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Experiment",
                "Type",
                "As of",
                "Decision",
                "Applied days",
                "Planned days",
                "Read date",
                "Currency",
                "Test spend",
                "Limit",
                "Gain metric",
                "Gain",
                "Minimum",
                "Reason",
            ]
        )
        writer.writerow(
            [
                plan.experiment,
                plan.kind,
                as_of,
                state,
                applied,
                plan.days,
                plan.ready,
                plan.currency,
                spend,
                plan.limit,
                GAIN[plan.kind],
                round(gain, 6) if gain is not None else None,
                plan.min_gain,
                reason,
            ]
        )
    return state


def run(args):
    if args.out.exists():
        raise ValueError("Choose a fresh --out folder. Keep earlier decisions intact.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp) / "result"
        folder.mkdir()
        if args.command == "demo":
            report = Path(tmp) / "proposal"
            subprocess.run(
                [
                    sys.executable,
                    Path(__file__).with_name("portfolio.py"),
                    "--demo",
                    "--out",
                    report,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            demo = cli().parse_args(
                [
                    "plan",
                    str(report),
                    "--id",
                    "channel-shift",
                    "--start",
                    "2026-06-16",
                    "--lag",
                    "14",
                    "--min-gain",
                    "35",
                    "--limit",
                    "1300",
                    "--out",
                    str(folder),
                ]
            )
            plan = from_report(demo)
            plan.save(folder)
            shutil.copyfile(ASSETS / "experiment/current.csv", folder / "daily.csv")
            state = readout(plan, folder / "daily.csv", args.as_of, True, folder)
        elif args.command == "plan":
            from_report(args).save(folder)
            state = "Planned"
        else:
            plan = Plan.load(args.plan)
            state = readout(
                plan,
                args.daily or args.plan / "daily.csv",
                args.as_of,
                args.verified,
                folder,
            )
        os.rename(folder, args.out)
    print(state, "·", args.out)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser(
        "plan", help="Prepare a blank log from a previous report directory"
    )
    plan.add_argument("report", type=Path)
    plan.add_argument("--id", required=True)
    plan.add_argument("--start", type=day, required=True)
    plan.add_argument(
        "--days",
        type=int,
        help="Full test days, at least the source window (7 for Meta)",
    )
    plan.add_argument(
        "--lag", type=int, help="Complete lag days, at least the source lag"
    )
    plan.add_argument("--min-events", type=int, default=10)
    plan.add_argument("--min-gain", required=True)
    plan.add_argument(
        "--limit", required=True, help="Maximum total spend on the test arm"
    )
    plan.add_argument("--pick", type=int, help="One-based index among actionable rows")
    plan.add_argument("--control")
    plan.add_argument("--variant")
    plan.add_argument("--cpa")
    plan.add_argument("--roas")
    review = commands.add_parser(
        "review", help="Review a saved plan and paired daily evidence"
    )
    review.add_argument("plan", type=Path)
    review.add_argument("--daily", type=Path)
    review.add_argument(
        "--verified",
        action="store_true",
        help="Confirm change history, comparable equal-sized arms, settled attribution and no conflicting edits",
    )
    review.add_argument("--as-of", type=day, required=True)
    demo = commands.add_parser(
        "demo", help="Walk a synthetic portfolio recommendation through readout"
    )
    demo.add_argument("--as-of", type=day, default=day("2026-07-07"))
    for command in (plan, review, demo):
        command.add_argument("--out", type=Path, required=True)
    return parser


if __name__ == "__main__":
    parser = cli()
    options = parser.parse_args()
    try:
        run(options)
    except ValueError as exc:
        parser.error(str(exc))
    except (
        OSError,
        csv.Error,
        IndexError,
        KeyError,
        InvalidOperation,
        OverflowError,
        subprocess.CalledProcessError,
    ):
        parser.error("Check the local report, daily CSV, plan dates and output paths.")
