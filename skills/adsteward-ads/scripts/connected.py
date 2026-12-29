"""Plan read-only MCP calls, then review the client's recorded responses offline."""

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from account_data import (
    META_EVENTS,
    account,
    identifier,
    meta_campaigns,
    number,
    reports,
    request,
    weekly_row,
)
from economics import day, read_table
from experiment import readout
from experiment_plan import ARMS, SETTINGS, Plan
from shared import ASSETS, clean


def weekly_calls(args):
    if args.lag < 0:
        raise ValueError("Use a nonnegative lag.")
    end = args.end or args.as_of - timedelta(days=args.lag + 1)
    if end >= args.as_of:
        raise ValueError("Select complete days before the export date.")
    return [
        request(
            args,
            end - timedelta(days=offset + 6),
            end - timedelta(days=offset),
            args.campaign_id,
        )
        for offset in (0, 7)
    ]


def test_calls(args, plan):
    if plan.kind == "portfolio":
        raise ValueError(
            "Store contributions require the paired order and cost log. Use experiment.py review."
        )
    if args.control_id == args.test_id:
        raise ValueError("Control and test must be different IDs.")
    end = min(plan.end, args.as_of - timedelta(days=1))
    first = day(plan.start)
    if first > end:
        raise ValueError("Wait for one full day of delivery.")
    if plan.kind == "google":
        if args.campaign_id or args.event != "purchase":
            raise ValueError("Use purchase and the two distinct Google campaign IDs.")
        return [
            request(args, first, end, campaign)
            for campaign in (args.control_id, args.test_id)
        ]
    calls = []
    for offset in range((end - first).days + 1):
        date = first + timedelta(days=offset)
        calls.append(request(args, date, date, args.campaign_id))
    return calls


def write_table(path, labels, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=labels)
        writer.writeheader()
        writer.writerows(rows)


def weekly(args, results, folder):
    excluded = meta_campaigns(results, args.event) if args.platform == "meta" else set()
    coverage = []
    currency = results[0]["currency"]
    paths = []
    for name, data in zip(("current", "previous"), results):
        all_rows = data["rows"]
        rows = [
            weekly_row(data, row, args.platform, args.event)
            for row in all_rows
            if row["campaign_id"] not in excluded
        ]
        if not rows:
            raise ValueError(
                "No comparable campaigns left. Check event type or narrow the requested scope."
            )
        path = folder.parent / f"{name}.csv"
        write_table(path, list(rows[0]), rows)
        paths.append(path)
        spend = sum(row["Cost"] for row in rows)
        total = sum(number(row, "spend") for row in all_rows)
        period = data["period"]
        coverage.append(
            f"- {period['since']} to {period['until']} · {len(rows)} of {len(all_rows)} rows used · {spend:,.2f} of {total:,.2f} {currency} spend."
        )
    command = [
        sys.executable,
        Path(__file__).with_name("weekly.py"),
        args.platform,
        paths[0],
        "--previous",
        paths[1],
        "--as-of",
        str(args.as_of),
        "--lag",
        str(args.lag),
        "--end",
        results[0]["period"]["until"],
        "--currency",
        currency,
        "--out",
        folder,
    ]
    if args.platform == "meta":
        command.extend(["--event-column", args.event])
    if args.cpa is not None:
        command.extend(["--cpa", args.cpa])
    if args.verified:
        command.append("--verified")
    if args.xlsx:
        command.append("--xlsx")
    subprocess.run(
        command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    report = folder / "weekly.md"
    content = report.read_text(encoding="utf-8")
    if args.demo:
        content = content.replace("Local exports ·", "Synthetic sample ·", 1)
    else:
        content = content.replace("Local exports ·", "AdSteward reads ·", 1)
    context = (
        f"AdSteward · {args.platform} · {args.event} · two complete seven-day responses"
    )
    if args.campaign_id:
        context += f" · campaign {args.campaign_id}"
    if excluded:
        notice = f"**Scoped comparison.** Campaigns excluded from both weeks due to another Meta event: {len(excluded)}."
        content = content.replace("\n\nSpend ", f"\n\n{notice}\n\nSpend ", 1)
        context += "\n\nExcluded campaign IDs · " + ", ".join(sorted(excluded))
    if args.platform == "google":
        context += "\n\nGoogle reports delivered campaigns. Row totals may differ from the source by cents due to rounding. Check account totals, budget ownership and edit history separately."
    report.write_text(
        content
        + "\n## Connected coverage\n\n"
        + context
        + "\n\n"
        + "\n".join(coverage)
        + "\n",
        encoding="utf-8",
    )
    (folder / "source.json").write_text(
        json.dumps({"account": args.account, "event": args.event}, indent=2) + "\n",
        encoding="utf-8",
    )
    return "Scoped weekly review" if excluded else "Weekly review"


def metrics_by_day(args, results):
    if args.platform == "google":
        return [
            {
                day(row["date"]): (
                    number(row, "spend"),
                    number(row, "purchases"),
                    number(row, "purchase_value"),
                )
                for row in data["rows"]
            }
            for data in results
        ]
    groups = [{}, {}]
    for data in results:
        date = day(data["period"]["since"])
        by_id = {row["ad_id"]: row for row in data["rows"]}
        for group, ad_id in zip(groups, (args.control_id, args.test_id)):
            row = by_id.get(ad_id)
            if row is None:
                continue
            if row["conversion_type"] not in (None, args.event):
                raise ValueError(
                    "The Meta outcome changed inside a test arm. Reconcile tracking before comparing."
                )
            group[date] = (number(row, "spend"), number(row, "conversions"))
    return groups


def experiment(args, plan, results, folder):
    if results[0]["currency"] != plan.currency:
        raise ValueError("The responses and plan use different currencies.")
    groups = metrics_by_day(args, results)
    fields = SETTINGS[plan.kind]
    settings_path = args.settings or args.plan / "daily.csv"
    rows = []
    required = [clean(label) for label in plan.headers]
    for _, source in read_table(settings_path, required):
        date = day(source["date"])
        row = {label: source[clean(label)] for label in plan.headers[:3]}
        for arm, values, planned in zip(ARMS, groups, (plan.original, plan.proposed)):
            for key, expected in zip(fields, planned):
                label = f"{arm} {key}"
                actual = source[clean(label)]
                if actual:
                    plan.setting(actual)
                if args.settings_matched and date < args.as_of:
                    if actual and plan.setting(actual) != plan.setting(expected):
                        raise ValueError(
                            "Recorded settings conflict with --settings-matched. Keep actual settings."
                        )
                    actual = expected
                row[label] = actual
            if date in values:
                for key, value in zip(plan.metrics, values[date]):
                    row[f"{arm} {key}"] = value
        rows.append(row)
    if len(rows) != plan.days:
        raise ValueError("Use the complete daily log generated with the plan.")
    folder.mkdir()
    daily = folder / "daily.csv"
    write_table(daily, plan.headers, rows)
    state = readout(plan, daily, args.as_of, args.verified, folder)
    with (folder / "readout.md").open("a", encoding="utf-8") as stream:
        source = (
            "confirmed against history"
            if args.settings_matched
            else "from the supplied daily log"
        )
        stream.write(
            f"\nAdSteward · {args.platform} · {args.event} · control ID {args.control_id} · test ID {args.test_id}. Settings {source}.\n"
        )
        if state in ("Incomplete", "Unconfirmed"):
            stream.write(
                "\nCheck missing delivery dates and actual settings. A missing entity is not evidence of zero spend.\n"
            )
    return state


def prepare(args):
    plan = None
    if args.command == "experiment":
        plan = Plan.load(args.plan)
        args.platform = plan.kind
        if plan.account:
            args.account = args.account or plan.account
            args.event = args.event or plan.event
            if (
                account(plan.kind, args.account) != plan.account
                or args.event != plan.event
            ):
                raise ValueError(
                    "Use the account and event from the original connected report."
                )
    elif args.demo:
        if any(
            (
                args.account,
                args.event,
                args.campaign_id,
                args.input,
                args.as_of,
                args.end,
                args.lag is not None,
            )
        ):
            raise ValueError("Run --demo separately from account inputs.")
        google = args.platform == "google"
        args.account = "1234567890" if google else "9876543210"
        args.event = "purchase" if google else "omni_purchase"
        args.as_of = day("2026-06-05")
        args.lag = 7
        args.input = str(ASSETS / "connected" / f"{args.platform}.json")
        args.verified = True
    if not args.account or not args.as_of or not args.event:
        raise ValueError("Supply --account, --event and the local --as-of date.")
    args.account = account(args.platform, args.account)
    if args.platform == "google" and args.event not in ("purchase", "primary"):
        raise ValueError("Choose purchase or primary for Google.")
    if args.platform == "meta" and args.event not in META_EVENTS:
        raise ValueError("Specify an exact supported Meta conversion_type.")
    if plan:
        return plan, test_calls(args, plan)
    if args.lag is None:
        raise ValueError("Specify the reporting --lag in complete days.")
    return None, weekly_calls(args)


def run(args):
    plan, calls = prepare(args)
    if not args.input:
        print(json.dumps(calls, indent=2))
        return
    if not args.out or args.out.exists():
        raise ValueError("Use a fresh --out directory to preserve earlier reports.")
    results = reports(args.input, calls)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp) / "report"
        if plan:
            state = experiment(args, plan, results, folder)
        else:
            state = weekly(args, results, folder)
        os.rename(folder, args.out)
    print(state, "·", args.out)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    week = commands.add_parser("weekly")
    week.add_argument("platform", choices=["google", "meta"])
    week.add_argument("--demo", action="store_true")
    week.add_argument("--lag", type=int)
    week.add_argument("--end", type=day)
    week.add_argument("--cpa")
    week.add_argument("--xlsx", action="store_true")
    follow = commands.add_parser("experiment")
    follow.add_argument("plan", type=Path)
    follow.add_argument("--control-id", type=identifier, required=True)
    follow.add_argument("--test-id", type=identifier, required=True)
    follow.add_argument(
        "--settings",
        type=Path,
        help="Daily log with actual settings. Metrics are refreshed from the reads.",
    )
    follow.add_argument(
        "--settings-matched",
        action="store_true",
        help="Owner confirmed both settings on every completed day against change history",
    )
    for command in (week, follow):
        command.add_argument("--account")
        command.add_argument(
            "--event",
            help="Google purchase or primary, or the exact Meta conversion_type",
        )
        command.add_argument("--as-of", type=day)
        command.add_argument("--campaign-id", type=identifier)
        command.add_argument(
            "--input",
            help="JSON array with tool, arguments and response for each read. Use - for stdin. Omit to list reads.",
        )
        command.add_argument(
            "--verified",
            action="store_true",
            help="Tracking, scope, maturity and any experiment assignments verified",
        )
        command.add_argument("--out", type=Path)
    return parser


if __name__ == "__main__":
    parser = cli()
    try:
        run(parser.parse_args())
    except json.JSONDecodeError:
        parser.error("Supply valid JSON responses from the authorized client.")
    except ValueError as exc:
        parser.error(str(exc))
    except subprocess.CalledProcessError:
        parser.error(
            "Weekly review failed. Check measurements, a positive CPA and openpyxl for --xlsx."
        )
    except (AttributeError, TypeError, KeyError, OSError, OverflowError, csv.Error):
        parser.error("Check the response schema, local plan and output paths.")
