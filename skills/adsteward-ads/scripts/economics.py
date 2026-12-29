"""Reconcile local paid orders once, independently of platform reporting."""

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import pairwise

from shared import clean, divide

CHANNELS = ("Google", "Meta")
TOTAL = "Combined"
ZERO = Decimal(0)
CENT = Decimal("0.01")


def read_table(path, required):
    # Fixed projections keep unexpected identifiers out of reports and errors.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        labels = [clean(label) for label in next(reader, [])]
        missing = set(required) - set(labels)
        if missing:
            raise ValueError("Missing columns: " + ", ".join(sorted(missing)))
        if "" in labels or len(labels) != len(set(labels)):
            raise ValueError("Remove blank or repeated column names.")
        for cells in reader:
            if not cells:
                continue
            if len(cells) != len(labels):
                raise ValueError(f"Check the column count on row {reader.line_num}.")
            yield reader.line_num, dict(zip(labels, (cell.strip() for cell in cells)))


def money(text, label):
    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", text):
        raise ValueError(f"Use a nonnegative amount in account units for {label}.")
    return Decimal(text)


def channel(text):
    if clean(text) in ("google", "google ads"):
        return "Google"
    if clean(text) in ("meta", "meta ads"):
        return "Meta"
    raise ValueError("Expected Google or Meta. Leave unresolved order ownership blank.")


def day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError("Use ISO dates such as 2026-05-28.") from None


@dataclass
class Economics:
    spend: Decimal = ZERO
    reported: Decimal | None = None
    budget: Decimal | None = None
    floor: Decimal | None = None
    ceiling: Decimal | None = None
    orders: int = 0
    retained: int = 0
    sales: Decimal = ZERO
    refunds: Decimal = ZERO
    cogs: Decimal = ZERO
    other: Decimal = ZERO
    downside: Decimal = ZERO
    upside: Decimal = ZERO
    largest: Decimal = ZERO

    def add(self, order):
        self.orders += 1
        self.retained += int(order.sales > order.refunds)
        self.sales += order.sales
        self.refunds += order.refunds
        self.cogs += order.cogs
        self.other += order.other
        self.largest = max(self.largest, order.contribution)

    @property
    def net(self):
        return self.sales - self.refunds

    @property
    def before_ads(self):
        return self.net - self.cogs - self.other

    @property
    def after_ads(self):
        return self.before_ads - self.spend

    @property
    def break_even_roas(self):
        return divide(self.net, self.before_ads) if self.before_ads > 0 else None

    @property
    def reported_roas(self):
        return divide(self.reported, self.spend)

    @property
    def break_even_cost(self):
        return divide(self.before_ads, self.orders) if self.before_ads > 0 else None


@dataclass
class Order:
    date: date
    sales: Decimal
    refunds: Decimal
    cogs: Decimal
    other: Decimal
    owners: set = field(default_factory=set, compare=False)
    claims: set = field(default_factory=set, compare=False)

    @property
    def contribution(self):
        return self.sales - self.refunds - self.cogs - self.other


@dataclass
class Window:
    start: date
    end: date
    channels: dict = field(default_factory=dict)
    total: Economics = field(default_factory=Economics)
    unknown: Economics = field(default_factory=Economics)
    overlap: int = 0
    repeats: int = 0
    with_claims: int = 0
    has_claim_column: bool = False

    @property
    def days(self):
        return (self.end - self.start).days + 1

    def add(self, order):
        self.total.add(order)
        if order.claims:
            self.with_claims += 1
        shared = len(order.claims) == 2
        self.overlap += int(shared)
        if len(order.owners) != 1:
            self.unknown.add(order)
            return
        owner = next(iter(order.owners))
        self.channels[owner].add(order)
        if shared:
            # Only one channel can own a given order. Measure each channel's
            # range across all assignments, including negative-margin orders.
            for name, ledger in self.channels.items():
                delta = -order.contribution if name == owner else order.contribution
                ledger.downside += min(ZERO, delta)
                ledger.upside += max(ZERO, delta)


def read_spend(path):
    required = ("store", "currency", "start", "end", "channel", "spend")
    windows = {}
    scopes = set()
    for line, row in read_table(path, required):
        try:
            scopes.add((row["store"], row["currency"].upper()))
            start, end = day(row["start"]), day(row["end"])
            if start > end:
                raise ValueError("Window start must precede or equal its end.")
            key = (start, end)
            if key not in windows:
                windows[key] = Window(start, end)
            window = windows[key]
            name = channel(row["channel"])
            if name in window.channels:
                raise ValueError("Use one spend row per channel and period.")
            ledger = Economics(spend=money(row["spend"], "spend"))
            for heading, attr in (
                ("reported revenue", "reported"),
                ("daily budget", "budget"),
                ("min daily", "floor"),
                ("max daily", "ceiling"),
            ):
                if row.get(heading):
                    setattr(ledger, attr, money(row[heading], heading))
            window.channels[name] = ledger
            window.total.spend += ledger.spend
        except ValueError as exc:
            raise ValueError(f"Spend row {line}: {exc}") from None
    if len(scopes) != 1:
        raise ValueError("Use a single store and currency in both tables.")
    store, currency = scopes.pop()
    if not store or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("Provide a store key and a three-letter currency.")
    ordered = [windows[k] for k in sorted(windows)]
    if any(set(w.channels) != set(CHANNELS) for w in ordered):
        raise ValueError("Supply Google and Meta spend for the same periods.")
    if any(a.end >= b.start for a, b in pairwise(ordered)):
        raise ValueError("Spend periods overlap.")
    return store, currency, ordered


def reconcile(spend_path, orders_path):
    store, currency, windows = read_spend(spend_path)
    required = (
        "store",
        "currency",
        "date",
        "order key",
        "sales",
        "refunds",
        "cogs",
        "other costs",
    )
    orders = {}
    for line, row in read_table(orders_path, required):
        try:
            if row["store"] != store or row["currency"].upper() != currency:
                raise ValueError("Store or currency differs from the spend file.")
            key = row["order key"]
            if not key or re.fullmatch(r"\d+(?:\.\d+)?[eE][+-]?\d+", key):
                raise ValueError("Preserve a stable order key as text.")
            entry = Order(
                day(row["date"]),
                money(row["sales"], "sales"),
                money(row["refunds"], "refunds"),
                money(row["cogs"], "cogs"),
                money(row["other costs"], "other costs"),
            )
            if entry.refunds > entry.sales:
                raise ValueError(
                    "Refunds exceed original sales. Check order adjustments."
                )
            if key not in orders:
                window = next(
                    (w for w in windows if w.start <= entry.date <= w.end), None
                )
                if window is None:
                    raise ValueError("Order date falls outside the spend periods.")
                orders[key] = window, entry
            else:
                window, previous = orders[key]
                if previous != entry:
                    raise ValueError(
                        "Conflicting date or amounts for a repeated order. Reconcile store records."
                    )
                window.repeats += 1
                entry = previous
            if row.get("owner"):
                entry.owners.add(channel(row["owner"]))
            window.has_claim_column = "claim" in row
            if row.get("claim"):
                entry.claims.add(channel(row["claim"]))
        except ValueError as exc:
            raise ValueError(f"Orders row {line}: {exc}") from None
    for window, order in orders.values():
        window.add(order)
    if any(not w.total.orders for w in windows):
        raise ValueError("Missing store orders for a spend period. Check coverage.")
    return currency, windows
