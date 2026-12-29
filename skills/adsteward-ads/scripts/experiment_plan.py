"""Freeze a selected, actionable recommendation and prepare its daily record."""

import csv
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from economics import CHANNELS, day, money, read_table
from weekly_history import inline

ARMS = ("Control", "Test")
SETTINGS = {"portfolio": CHANNELS, "google": ("budget",), "meta": ("creative",)}
OUTCOME = {"portfolio": "pre-ad contribution", "google": "purchase value"}
GAIN = {
    "portfolio": "additional contribution after ads",
    "google": "additional purchases",
    "meta": "lower cost per event",
}


def code(text):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", text):
        raise ValueError(
            "Use a short local identifier with letters, digits, dots, dashes or underscores."
        )
    return text


def roas_floor(text):
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,12})?", text) or Decimal(text) <= 0:
        raise ValueError("Use a positive Google purchase ROAS floor.")
    return Decimal(text)


@dataclass(frozen=True)
class Plan:
    experiment: str
    kind: str
    subject: str
    currency: str
    original: list
    proposed: list
    start: str
    days: int
    lag: int
    limit: str
    min_gain: str
    min_events: int
    cpa: str | None
    roas: str | None
    sample: bool
    account: str | None = None
    event: str | None = None

    def __post_init__(self):
        code(self.experiment)
        if (self.account is not None or self.event is not None) and (
            not re.fullmatch(r"[0-9]{1,30}", self.account or "")
            or not re.fullmatch(r"[a-z_.]{1,65}", self.event or "")
        ):
            raise ValueError("Check the account and event from the connected source.")
        if self.kind not in SETTINGS or not re.fullmatch("[A-Z]{3}", self.currency):
            raise ValueError("Check the experiment type and currency.")
        if (
            not isinstance(self.subject, str)
            or not self.subject.strip()
            or not isinstance(self.sample, bool)
        ):
            raise ValueError("Check the source report.")
        day(self.start)
        if any(
            type(value) is not int for value in (self.days, self.lag, self.min_events)
        ):
            raise ValueError("Use whole days and a whole event threshold.")
        if not 2 <= self.days <= 366 or self.lag < 0 or self.min_events < 1:
            raise ValueError(
                "Use 2–366 full days, a nonnegative lag and a positive event minimum."
            )
        if not money(self.limit, "spend limit") or not money(
            self.min_gain, "minimum gain"
        ):
            raise ValueError(
                "Predeclare a positive spend limit and meaningful minimum gain."
            )
        for settings in (self.original, self.proposed):
            if not isinstance(settings, list) or len(settings) != len(
                SETTINGS[self.kind]
            ):
                raise ValueError("Check the number of planned settings.")
        original = [self.setting(x) for x in self.original]
        proposed = [self.setting(x) for x in self.proposed]
        if original == proposed:
            raise ValueError("No change was proposed.")
        if self.kind == "google":
            roas_floor(self.roas)
            if proposed[0] <= original[0]:
                raise ValueError("Expected a Google campaign increase.")
        if self.kind == "portfolio" and sum(proposed) < sum(original):
            raise ValueError("Expected a portfolio transfer or increase.")
        if self.cpa is not None and not money(self.cpa, "CPA"):
            raise ValueError("Use a positive --cpa ceiling.")
        if self.kind != "google" and self.roas is not None:
            raise ValueError("Use --roas for Google campaign tests only.")
        if self.kind == "portfolio" and self.cpa is not None:
            raise ValueError("Use contribution after ads for the portfolio test.")

    def setting(self, text):
        return code(text) if self.kind == "meta" else money(text, "daily budget")

    @property
    def end(self):
        return day(self.start) + timedelta(days=self.days - 1)

    @property
    def ready(self):
        return self.end + timedelta(days=self.lag + 1)

    @property
    def metrics(self):
        return (
            ("spend", "events", OUTCOME[self.kind])
            if self.kind in OUTCOME
            else ("spend", "events")
        )

    @property
    def headers(self):
        labels = (*SETTINGS[self.kind], *self.metrics)
        return [
            "Experiment",
            "Date",
            "Currency",
            *[f"{arm} {field}" for arm in ARMS for field in labels],
        ]

    def settings_text(self, values):
        return ", ".join(
            f"{field} {value}" for field, value in zip(SETTINGS[self.kind], values)
        )

    def guardrails(self):
        limits = [
            f"Minimum gain {self.min_gain} in {GAIN[self.kind]}. Need {self.min_events} events per arm. Test-arm spend limit {self.limit}."
        ]
        if self.cpa:
            limits.append(f"Cost per event ceiling {self.cpa}.")
        if self.roas:
            limits.append(f"Purchase ROAS floor {self.roas}×.")
        return " ".join(limits)

    def brief(self):
        lines = [
            f"# Experiment {self.experiment}",
            f"{'Synthetic example' if self.sample else 'Local plan'} · {self.currency} · {inline(self.subject)}",
            f"Control — {self.settings_text(self.original)}.",
            f"Test — {self.settings_text(self.proposed)}.",
            f"Run {self.start} through {self.end}. Use complete account-local days. Read on or after {self.ready} after {self.lag} complete lag days.",
            self.guardrails(),
        ]
        lines.extend(
            [
                "Use simultaneous, comparable, equal-sized arms with independent assignment. Confirm funding for both arms and keep other changes out of the test.",
                "Record actual settings and aggregate outcomes in daily.csv. A proposal alone provides no evidence of execution.",
                "Stop at the spend limit. At maturity restore the control if the guardrails fail or the primary result fails to improve. Treat thin or fragile gains as inconclusive.",
            ]
        )
        return "\n\n".join(lines) + "\n"

    def save(self, folder):
        data = asdict(self)
        if self.account is None:
            del data["account"], data["event"]
        (folder / "plan.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (folder / "plan.md").write_text(self.brief(), encoding="utf-8")
        with (folder / "daily.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as stream:
            writer = csv.writer(stream)
            writer.writerow(self.headers)
            for offset in range(self.days):
                writer.writerow(
                    [
                        self.experiment,
                        day(self.start) + timedelta(days=offset),
                        self.currency,
                    ]
                    + [""] * (len(self.headers) - 3)
                )

    @classmethod
    def load(cls, folder):
        try:
            return cls(**json.loads((folder / "plan.json").read_text(encoding="utf-8")))
        except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
            raise ValueError(
                "Check the saved plan.json or recreate the plan from its report."
            ) from None


@dataclass(frozen=True)
class Requirements:
    days: int
    lag: int
    cpa: str | None = None
    roas: str | None = None

    def apply(self, args):
        days = self.days if args.days is None else args.days
        lag = self.lag if args.lag is None else args.lag
        if days < self.days or lag < self.lag:
            raise ValueError(
                f"Allow at least {self.days} test days and {self.lag} lag days from the source report."
            )
        cpa = self.cpa if args.cpa is None else args.cpa
        roas = self.roas if args.roas is None else args.roas
        if self.cpa and money(cpa, "CPA") > money(self.cpa, "source CPA"):
            raise ValueError(f"Keep the source CPA ceiling of {self.cpa} or lower.")
        if self.roas and roas_floor(roas) < roas_floor(self.roas):
            raise ValueError(f"Keep the source ROAS floor of {self.roas} or higher.")
        return Requirements(days, lag, cpa, roas)


def portfolio_source(folder):
    columns = ("channel", "currency", "daily budget", "test daily budget", "change")
    rows = list(read_table(folder / "budget.csv", columns))
    budgets = {row["channel"]: row for _, row in rows}
    if len(rows) != 2 or set(budgets) != set(CHANNELS):
        raise ValueError("Expected exactly one budget setting for each channel.")
    currency = budgets["Google"]["currency"]
    old, new = [], []
    for name in CHANNELS:
        row = budgets[name]
        before = money(row["daily budget"], "original budget")
        after = money(row["test daily budget"], "proposed budget")
        if row["currency"] != currency or after - before != Decimal(row["change"]):
            raise ValueError(
                "The currency or daily change conflicts with the source budgets."
            )
        old.append(str(before))
        new.append(str(after))
    if not any(Decimal(b) > Decimal(a) for a, b in zip(old, new)):
        raise ValueError("No eligible portfolio budget test in this report.")
    dates = []
    for _, row in read_table(folder / "profit.csv", ("end", "scope", "currency")):
        if row["currency"] != currency:
            raise ValueError("The store and budget reports use different currencies.")
        if row["scope"] == "Combined":
            dates.append(day(row["end"]))
    if not dates:
        raise ValueError("Missing store reporting period.")
    text = (folder / "portfolio.md").read_text(encoding="utf-8")
    timing = re.search(
        r"After (\d+) complete test days plus (\d+) days of lag, restore prior settings",
        text,
    )
    if not timing:
        raise ValueError(
            "Missing portfolio test window. Regenerate the budget recommendation."
        )
    return (
        "portfolio",
        "Combined Google and Meta",
        currency,
        old,
        new,
        max(dates),
        "Synthetic example" in text,
        Requirements(int(timing[1]), int(timing[2])),
    )


def weekly_requirements(folder, kind, text):
    # v1.4 weekly reports store the Meta lag and CPA only in the evidence notes.
    if kind == "meta":
        html = (folder / "creatives/report.html").read_text(encoding="utf-8")
        match = re.search(
            r"<li>Tracking verified · lag cleared\. Export date [0-9-]+, lag (\d+) days\. Target CPA (n/a|[0-9,.]+)\.</li>",
            html,
        )
        if not match:
            raise ValueError(
                "Check the Meta tracking, lag and target in the original creative report."
            )
        cpa = None if match[2] == "n/a" else match[2].replace(",", "")
        return Requirements(7, int(match[1]), cpa)
    match = re.search(
        r"^After (\d+) complete days plus (\d+) days of lag, reverse a test if ROAS falls below "
        r"([0-9.e+-]+)×(?: or CPA exceeds ([0-9,.]+))?\.$",
        text,
        re.MULTILINE,
    )
    if not match:
        raise ValueError(
            "Check the Google test window and guardrails in the original weekly report."
        )
    cpa = match[4].replace(",", "") if match[4] else None
    return Requirements(int(match[1]), int(match[2]), cpa, match[3])


def weekly_source(folder, pick, control, variant):
    text = (folder / "weekly.md").read_text(encoding="utf-8")
    info = text.splitlines()
    if len(info) < 3:
        raise ValueError("Check the source weekly report.")
    end = datetime.strptime(info[0].rsplit(" to ", 1)[-1], "%d %b %Y").date()
    currency = info[2].split(" · ")[1]
    if info[0].startswith("# Google campaigns"):
        kind, directory, decision = "google", "budget", "Capped test"
    elif info[0].startswith("# Meta ads"):
        kind, directory, decision = "meta", "creatives", "Test a new hook"
    else:
        raise ValueError("Expected a Google or Meta weekly report.")
    source = folder / directory / "review.csv"
    if not source.is_file():
        raise ValueError("No eligible test evidence in this weekly report.")
    rows = [
        row
        for _, row in read_table(source, ("entity", "decision"))
        if row["decision"] == decision
    ]
    if not rows:
        raise ValueError("This review has no eligible test.")
    if len(rows) > 1 and pick is None:
        raise ValueError(
            f"Select --pick 1 to {len(rows)} among the eligible rows in report order."
        )
    index = 1 if pick is None else pick
    if not 1 <= index <= len(rows):
        raise ValueError("Check --pick against the eligible rows in report order.")
    row = rows[index - 1]
    if kind == "google":
        before = money(row["current daily budget"], "original budget")
        after = money(row["test daily budget"], "proposed budget")
        if after <= before or after - before != money(
            row["extra per day"], "extra per day"
        ):
            raise ValueError("Inconsistent source campaign budget.")
        old, new = [str(before)], [str(after)]
    else:
        if not control or not variant:
            raise ValueError(
                "Name the two distinct creative codes with --control and --variant."
            )
        old, new = [code(control)], [code(variant)]
    return (
        kind,
        row["entity"],
        currency,
        old,
        new,
        end,
        info[2].startswith("Synthetic sample"),
        weekly_requirements(folder, kind, text),
    )


def from_report(args):
    if (args.report / "portfolio.md").is_file():
        if args.pick is not None:
            raise ValueError(
                "The portfolio transfer is one combined change. Omit --pick."
            )
        source = portfolio_source(args.report)
    else:
        source = weekly_source(args.report, args.pick, args.control, args.variant)
    kind, subject, currency, old, new, end, sample, source_limits = source
    limits = source_limits.apply(args)
    if kind != "meta" and (args.control or args.variant):
        raise ValueError("Only a Meta creative test accepts --control and --variant.")
    if args.start <= end + timedelta(days=source_limits.lag):
        raise ValueError(
            "Start after the source reporting window and its reporting lag."
        )
    connection = {}
    source_path = args.report / "source.json"
    if kind != "portfolio" and source_path.is_file():
        connection = json.loads(source_path.read_text(encoding="utf-8"))
        if (
            not isinstance(connection, dict)
            or set(connection) != {"account", "event"}
            or not all(isinstance(x, str) for x in connection.values())
        ):
            raise ValueError("Check the connected report source.json.")
    return Plan(
        args.id,
        kind,
        subject,
        currency,
        old,
        new,
        args.start.isoformat(),
        limits.days,
        limits.lag,
        args.limit,
        args.min_gain,
        args.min_events,
        limits.cpa,
        limits.roas,
        sample,
        **connection,
    )
