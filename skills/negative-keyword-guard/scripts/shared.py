"""Local report engine. Edit tools/shared.py and run tools/sync.py to refresh the standalone copies."""

from __future__ import annotations

import argparse
import csv
import html
import io
import math
import os
import re
import shutil
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ALIASES = {
    "account": [
        "account id",
        "customer id",
        "account",
        "account name",
        "客户 id",
        "账户编号",
    ],
    "currency": ["currency code", "currency", "account currency", "货币代码", "币种"],
    "campaign": [
        "campaign",
        "campaign name",
        "广告系列",
        "广告系列名称",
        "广告活动名称",
    ],
    "campaign_id": ["campaign id", "广告系列 id", "广告系列编号"],
    "group": [
        "ad group",
        "ad group name",
        "ad set name",
        "ad set",
        "广告组",
        "广告组名称",
    ],
    "group_id": ["ad group id", "ad set id", "广告组 id", "广告组编号"],
    "ad": ["ad name", "ad", "广告名称"],
    "ad_id": ["ad id", "广告编号", "广告 id"],
    "term": ["search term", "query", "搜索字词", "搜索词"],
    "sku": ["item id", "product item id", "product id", "商品 id", "商品编号"],
    "product": ["product title", "title", "商品标题"],
    "cost": ["cost", "amount spent", "spend", "费用", "花费金额", "花费"],
    "clicks": ["link clicks", "clicks", "链接点击量", "点击次数"],
    "impressions": ["impressions", "impr.", "impr", "展示次数", "展示量"],
    "events": [
        "purchases",
        "website purchases",
        "conversions",
        "购买次数",
        "网站购物次数",
        "转化次数",
    ],
    "value": [
        "purchases conversion value",
        "website purchases conversion value",
        "purchase conversion value",
        "conv. value",
        "conversion value",
        "转化价值",
        "购物转化价值",
    ],
    "freq": ["frequency", "频次"],
    "budget_loss": ["search lost is (budget)", "search lost is (budget) %"],
    "rank_loss": ["search lost is (rank)", "search lost is (rank) %"],
    "status": [
        "delivery status",
        "delivery",
        "campaign status",
        "ad set delivery",
        "ad delivery",
        "campaign delivery",
        "status",
    ],
    "inventory": ["availability", "stock status"],
    "keyword": ["keyword", "search keyword"],
    "linked": ["added/excluded", "added / excluded"],
    "budget": ["daily budget", "campaign daily budget", "budget"],
    "ownership": ["budget type", "budget ownership"],
    "edit": ["days since edit", "days since last edit"],
    "limited": ["budget limited"],
    "day": ["day", "date", "日期"],
    "start": ["reporting starts", "reporting start", "报告开始日期"],
    "end": ["reporting ends", "reporting end", "报告结束日期"],
    "attribution": ["attribution setting", "attribution window"],
    "platform": ["platform name", "ad platform", "platform"],
}


def clean(s):
    return " ".join(s.lower().replace("_", " ").strip().split())


def divide(x, y):
    return x / y if x is not None and y else None


def relative(now, before):
    ratio = divide(now, before)
    return ratio - 1 if ratio is not None else None


def pct(x):
    return f"{x:.1%}" if x is not None else "n/a"


def amount(x):
    return f"{x:,.2f}" if x is not None else "n/a"


def number(s, comma=False):
    text = s.strip().replace("\u00a0", "").replace("\u202f", "")
    text = re.sub(r"^(?:[A-Z]{3}\s+|[$€£¥₹]\s*)", "", text)
    if comma:
        text = text.translate(str.maketrans(",.", ".,"))
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        raise ValueError(
            f"Unrecognized nonnegative amount {s!r}. Check --decimal-comma or the selected event."
        )
    try:
        n = Decimal(text.replace(",", ""))
    except InvalidOperation as e:
        raise ValueError("Invalid amount") from e
    if n > 10**16:
        raise ValueError("Check units (use account currency, not micros)")
    return float(n)


def load_rows(path):
    raw = path.read_bytes()
    text = raw.decode(
        "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    )
    for sep in ("\t", ",", ";"):
        reader = csv.reader(
            io.StringIO(text, newline=""), delimiter=sep, skipinitialspace=True
        )
        for i, header in enumerate(reader):
            if i >= 15:
                break
            labels = [clean(c) for c in header]
            if len(labels) < 2 or not any(
                re.sub(r" [(（][a-z]{3}[)）]$", "", c) in ALIASES["cost"]
                for c in labels
            ):
                continue
            if len(set(labels)) != len(labels) or "" in labels:
                raise ValueError("Remove blank or duplicate column headings.")
            return labels, reader
    raise ValueError(
        "Expected a CSV with Cost, Spend or Amount spent (USD). Export a flat table."
    )


def parse_share(text, comma):
    if text in ("", "--", "—", "-") or text.startswith(("<", ">")):
        return None
    value = number(text.rstrip("%"), comma)
    if text.endswith("%"):
        value /= 100
    if value > 1:
        raise ValueError("Use 25% or 0.25 for impression share.")
    return value


@dataclass
class Stats:
    name: str
    scope: tuple
    fields: dict
    spend: float = 0
    conversions: float = 0
    value: float | None = 0
    clicks: float | None = 0
    impressions: float | None = 0
    rows: list = field(default_factory=list)

    def add(self, row, metrics, line):
        self.spend += metrics["cost"]
        self.conversions += metrics["events"]
        for attr in ("value", "clicks", "impressions"):
            old = getattr(self, attr)
            val = metrics.get(attr)
            setattr(self, attr, None if old is None or val is None else old + val)
        self.rows.append(line)
        # Frequency and lost share are non-additive. Only use one row per window.
        if len(self.rows) > 1:
            for attr in (
                "freq",
                "budget_loss",
                "rank_loss",
                "budget",
                "edit",
                "limited",
                "ownership",
            ):
                self.fields.pop(attr, None)
            for attr in ("status", "inventory", "linked", "keyword"):
                if self.fields.get(attr) != row.get(attr):
                    self.fields[attr] = "mixed"

    @property
    def cpa(self):
        return divide(self.spend, self.conversions)

    @property
    def ctr(self):
        return divide(self.clicks, self.impressions)

    @property
    def cvr(self):
        return divide(self.conversions, self.clicks)

    @property
    def cpm(self):
        return divide(self.spend * 1000, self.impressions)

    @property
    def roas(self):
        return divide(self.value, self.spend)

    @property
    def unstable(self):
        return clean(self.fields.get("status", "")) not in (
            "",
            "active",
            "enabled",
            "eligible",
            "running",
            "delivering",
            "limited by budget",
        )


def identity(row, level, scope):
    parts = []
    dims = ["campaign"]
    if level in ("ad", "group") or (level == "term" and scope == "group"):
        dims.append("group")
    if level in ("ad", "sku", "term"):
        dims.append(level)
    for dim in dims:
        val = row.get(dim + "_id") or row.get(dim)
        if dim + "_id" in row and (
            not row[dim + "_id"]
            or re.fullmatch(r"\d+([.]\d+)?[eE][+-]?\d+", row[dim + "_id"])
        ):
            raise ValueError(f"Missing or rounded {dim} ID. Export IDs as text.")
        if not val:
            raise ValueError(f"Missing {dim}. Include {dim} name or ID for every row.")
        parts.append(clean(val) if dim == "term" else val)
    label = []
    for dim in dims:
        title = row.get("product" if dim == "sku" else dim, "")
        code = row.get("sku" if dim == "sku" else dim + "_id", "")
        label.append(f"{title} [{code}]" if title and code else title or code)
    return tuple(parts), " / ".join(label)


def columns(header, args, required):
    fields = {}
    for key, choices in ALIASES.items():
        if key == "events" and args.event_column:
            choices = [clean(args.event_column)]
        if key == "value" and args.value_column:
            choices = [clean(args.value_column)]
        for alias in choices:
            if alias in header:
                fields[key] = alias
                break
    for key in ("cost", "value", "budget"):
        for label in header:
            bare = re.sub(r" [(（][a-z]{3}[)）]$", "", label)
            if bare != label and bare in ALIASES[key]:
                if key in fields and key == "value" and args.value_column:
                    continue
                if key in fields:
                    raise ValueError(f"Choose one {key} column.")
                fields[key] = label
                args.scopes["currency"].add(label[-4:-1].upper())
    for key in ("events", "value"):
        selected = getattr(args, "event_column" if key == "events" else "value_column")
        if selected and key not in fields:
            raise ValueError(f"Missing requested column {selected}")
        if not selected and len(set(header) & set(ALIASES[key])) > 1:
            raise ValueError(
                "Select one matched event and value pair with --event-column and --value-column."
            )
    missing = set(required) | {"cost", "events"}
    missing -= fields.keys()
    if missing:
        raise ValueError(
            "Missing columns: "
            + ", ".join(sorted(missing))
            + ". Specify --event-column for custom outcomes."
        )
    if (
        args.meta
        and "clicks" in fields
        and fields["clicks"] not in ("link clicks", "链接点击量")
    ):
        raise ValueError("Use Meta Link clicks, not all clicks.")
    if (
        args.kind == "pmax-product-audit"
        and fields["events"] in ("conversions", "转化次数")
        and not args.event_column
    ):
        raise ValueError(
            "Confirm purchase-only Conversions, then pass --event-column Conversions, or export Purchases."
        )
    if (
        args.kind == "ads-scaling-advisor"
        and fields["events"] in ("conversions", "转化次数")
        and not args.event_column
    ):
        raise ValueError(
            "Verify purchase-only outcomes and specify --event-column before modeling a budget."
        )
    return fields


def period(args, baseline=False):
    end = args.end
    days = args.days
    if baseline:
        if args.kind == "negative-keyword-guard":
            days = args.history_days
        else:
            end -= timedelta(days=days)
    return end - timedelta(days=days - 1), end


def daily_date(row):
    day = row.get("day") or row.get("start")
    if not day or any(row.get(key, day) != day for key in ("day", "start", "end")):
        raise ValueError(
            "Use Day, Date or matching Reporting starts and ends for daily data."
        )
    if "day" not in row and "end" not in row:
        raise ValueError("Include Reporting ends to verify daily rows.")
    return date.fromisoformat(day)


def read(path, args, level, required, baseline=False):
    labels, reader = load_rows(path)
    columns_used = columns(labels, args, required)
    for key in (
        "account",
        "campaign_id",
        "group_id",
        "ad_id",
        "events",
        "clicks",
        "value",
        "attribution",
        "platform",
    ):
        if (
            key.endswith("_id")
            and key != "campaign_id"
            and level in ("campaign", "sku")
        ):
            continue
        if key == "group_id" and args.scope == "campaign" and level == "term":
            continue
        if key == "clicks" and "clicks" not in required:
            continue
        if key == "value" and level not in ("term", "campaign"):
            continue
        args.scopes[key + " header"].add(columns_used.get(key, "absent"))
    groups = {}
    seen = set()
    grain_types = set()
    totals = 0
    start, end = period(args, baseline)
    if args.daily:
        windows = [{} for _ in range(9)]
        days_seen = [set() for _ in windows]
        outside = 0
        start = end - timedelta(days=len(windows) * args.days - 1)
    for cells in reader:
        line = reader.line_num
        if not any(c.strip() for c in cells):
            continue
        if re.match(
            r"^(total:|grand total$|总计[:：])", cells[0].strip(), re.IGNORECASE
        ):
            totals += 1
            continue
        if len(cells) != len(labels):
            raise ValueError(
                f"{path.name} row {line}: expected {len(labels)} fields, got {len(cells)}."
            )
        raw = dict(zip(labels, (c.strip() for c in cells)))
        row = {key: raw[label] for key, label in columns_used.items()}
        if any(
            re.match(r"^(total:|总计[:：])", row.get(f, ""), re.IGNORECASE)
            for f in ("campaign", "group", "term", "sku")
        ):
            totals += 1
            continue
        try:
            if args.daily:
                day = daily_date(row)
                if not start <= day <= end:
                    outside += 1
                    continue
                index = (end - day).days // args.days
                groups = windows[index]
                days_seen[index].add(day)
                # Daily rates and settings cannot stand in for the full window,
                # even when an entity only delivered on a single day.
                for key in (
                    "freq",
                    "rank_loss",
                    "budget_loss",
                    "budget",
                    "edit",
                    "ownership",
                    "limited",
                ):
                    row.pop(key, None)
            for k in ("account", "currency", "attribution", "platform"):
                if k in row:
                    if not row[k]:
                        raise ValueError(f"Empty {k}")
                    args.scopes[k].add(row[k].upper() if k == "currency" else row[k])
            if (
                "start" in row
                and "end" in row
                and row.get("day")
                and not row["start"] <= row["day"] <= row["end"]
            ):
                raise ValueError("Day outside the supplied row period")
            for name in ("start", "end", "day"):
                if name in row and not start <= date.fromisoformat(row[name]) <= end:
                    raise ValueError(f"{name} outside {start} to {end}")
            if row.get("start", "") > row.get("end", "") and "end" in row:
                raise ValueError("Reversed dates")
            key, label = identity(row, level, args.scope)
            detail = ()
            if level == "term":
                detail = (row.get("group_id") or row.get("group"), row.get("keyword"))
            if "start" in row and "end" in row and row["start"] != row["end"]:
                if row["start"] != str(start) or row["end"] != str(end):
                    raise ValueError(
                        "Use daily or complete window exports. Check --days and --end."
                    )
                day = row.get("day")
            else:
                day = row.get("day") or row.get("start") or row.get("end")
            grain_types.add(bool(day))
            if len(grain_types) > 1:
                raise ValueError("Overlapping daily and whole-window data.")
            grain = (key, detail, date.fromisoformat(day) if day else None)
            if grain in seen:
                raise ValueError(
                    "Repeated entity and date. Remove breakdowns, or supply unique IDs."
                )
            seen.add(grain)
            if level == "term" and row.get("keyword"):
                positive = clean(row["keyword"]).strip('[]"')
                if positive:
                    args.positives[key[:-1]].add(positive)
            metrics = {}
            for f in (
                "cost",
                "events",
                "value",
                "clicks",
                "impressions",
                "freq",
                "budget",
                "edit",
            ):
                if f not in row:
                    continue
                v = row[f]
                if not v or v in ("--", "-", "—", "N/A"):
                    if f == "events" and args.blank_zero:
                        v = "0"
                        args.filled += 1
                    elif f in required or f in ("events", "cost"):
                        raise ValueError(
                            f"Missing {f}. Confirm the data. --blank-zero applies only to outcomes."
                        )
                    else:
                        row.pop(f, None)
                        continue
                if f in ("cost", "value", "budget") and v[0] in "$€£¥₹":
                    args.scopes["symbol"].add(v[0])
                if f in ("cost", "value", "budget") and re.match(r"^[A-Z]{3}\s+", v):
                    args.scopes["currency"].add(v[:3])
                metrics[f] = number(v, args.decimal_comma)
                row[f] = metrics[f]
            for field_name in ("clicks", "impressions", "edit"):
                if field_name in metrics and not metrics[field_name].is_integer():
                    raise ValueError(
                        f"Expected whole number for {field_name}. Check number format."
                    )
            for f in ("rank_loss", "budget_loss"):
                if f in row:
                    row[f] = parse_share(row[f], args.decimal_comma)
            if key not in groups:
                groups[key] = Stats(label, key[:-1], row.copy())
            groups[key].add(row, metrics, line)
        except ValueError as exc:
            raise ValueError(f"{path.name} row {line}: {exc}") from exc
    if args.daily:
        for index, days in enumerate(days_seen):
            if len(days) == args.days:
                continue
            week_end = end - timedelta(days=index * args.days)
            missing = min(
                {week_end - timedelta(days=i) for i in range(args.days)} - days
            )
            if index < 2:
                raise ValueError(
                    f"Missing daily coverage on {missing}. Verify the last 14 days, including zero-delivery days."
                )
            if any(days_seen[index:]):
                args.history_gap = f"History stops before the incomplete week ending {week_end}. Check coverage on {missing}."
                args.notes.append(args.history_gap)
            windows = windows[:index]
            break
        args.notes.append(
            f"{path.name} · {len(windows)} complete weeks through {end} · {outside} rows outside the 63-day window · {totals} totals skipped."
        )
        args.weeks = windows
        return windows[0]
    if not groups:
        raise ValueError(f"{path.name} contains no usable records.")
    args.notes.append(
        f"{path.name} · {start} to {end} · {len(groups)} groups · {totals} totals skipped"
    )
    return groups


def overview(items):
    rows = list(items)
    cost = sum(x.spend for x in rows)
    events = sum(x.conversions for x in rows)
    return cost, events, divide(cost, events)


@dataclass
class Finding:
    item: Stats
    decision: str
    evidence: str
    action: str
    priority: int
    before: Stats | None = None
    extra: dict = field(default_factory=dict)
    matches: list[tuple[str, str, float, float | None]] = field(default_factory=list)

    def record(self):
        x, b = self.item, self.before
        return {
            "Priority": self.priority,
            "Decision": self.decision,
            "Entity": x.name,
            "Evidence": self.evidence,
            "Review next": self.action,
            "Spend": x.spend if x.rows else None,
            "Events": x.conversions if x.rows else None,
            "CPA": x.cpa,
            "Value": x.value,
            "ROAS": x.roas,
            "Clicks": x.clicks,
            "Impressions": x.impressions,
            "Prior spend": b.spend if b else None,
            "Prior events": b.conversions if b else None,
            "Prior CPA": b.cpa if b else None,
            "Prior clicks": b.clicks if b else None,
            "Prior impressions": b.impressions if b else None,
            "Prior value": b.value if b else None,
            "Current rows": ", ".join(map(str, x.rows)),
            "Comparison rows": ", ".join(map(str, b.rows)) if b else "",
            **self.extra,
        }


def money_screen(x, args):
    if x.conversions or not x.clicks or not args.cpa:
        return None
    # Zero successes in n independent Bernoulli trials. A screening diagnostic, never a causal claim.
    ceiling = 1 - math.pow(0.05, 1 / x.clicks)
    needed = x.spend / x.clicks / args.cpa
    return (
        needed > ceiling,
        f"0/{x.clicks:g} clicks. 95% upper CVR {pct(ceiling)} vs {pct(needed)} needed at target CPA.",
    )


def common_hold(x, args):
    if x.unstable:
        return "Verify delivery, learning status and recent edits first."
    if not args.mature:
        return "Wait for a mature conversion window and confirm tracking."
    if x.spend == 0:
        return "Check delivery and reporting dates."
    return ""


REPORT_CSS = """
:root{--ink:#202326;--muted:#5f666d;--line:#dcdfe2;--rule:#aeb4ba;--head:#f4f5f6;--selected:#edf3fa;--worse:#a3312a;--better:#28683f}
*{box-sizing:border-box}
body{margin:0 auto;max-width:1360px;padding:18px 24px 32px;background:#fff;color:var(--ink);font:13px/1.42 "Segoe UI","Helvetica Neue",Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums lining-nums;overflow-wrap:anywhere}
h1,h2,h3,p,dl,dd{margin:0}
h1{font-size:18px;line-height:1.3;font-weight:600}
h2{font-size:15px;line-height:1.35;font-weight:600}
h3{font-size:13px;font-weight:600;margin-bottom:6px}
.top{display:flex;justify-content:space-between;gap:6px 24px;flex-wrap:wrap;align-items:baseline}
.muted,.prior{color:var(--muted)}
.scope{display:flex;flex-wrap:wrap;gap:3px 24px;margin-top:5px;color:var(--muted)}
.totals{display:flex;flex-wrap:wrap;gap:6px 32px;margin:12px 0 20px;padding:9px 0;border:solid var(--line);border-width:1px 0}
.totals div{display:flex;gap:8px}.totals dt{color:var(--muted)}.totals dd{font-weight:600}
.lead{margin-bottom:26px}
.lead h2{font-size:20px}
.lead .result{font-size:16px;line-height:1.45;margin:5px 0 4px}
.panes{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);gap:32px;margin-top:16px;align-items:start}
.section{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 24px;align-items:baseline;margin-bottom:7px}
table{width:100%;border-collapse:collapse}
th,td{padding:7px 9px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);font-weight:400}
thead th{background:var(--head);color:#42484e;font-size:12px;line-height:1.3;font-weight:600;vertical-align:bottom;border-top:1px solid var(--line);border-bottom-color:var(--rule);overflow-wrap:normal}
tbody th,.strong{font-weight:600}
.num{text-align:right;white-space:nowrap}
thead .num{white-space:normal}
.prior,.context{display:block;font-size:12px;font-weight:400}
.context{color:var(--muted)}
.worse{color:var(--worse)}.better{color:var(--better)}
.selected{background:var(--selected)}
.period th{background:#fff;color:var(--muted);font-size:12px;padding-top:11px}
.review .entity{width:17%}.review .finding{width:29%}
.finding b{display:block;font-weight:600}
.note{display:block;margin-top:3px;color:var(--muted)}
.matches{table-layout:fixed}
.matches th:nth-child(1){width:42%}.matches th:nth-child(2){width:26%}.matches th:nth-child(3){width:13%}
summary{cursor:pointer;color:#1f5796}
details[open] summary{margin-bottom:7px}
details .matches{max-width:760px}
footer{margin-top:28px;padding-top:12px;border-top:1px solid var(--line);color:#454b51}
footer ul{margin:6px 0 0;padding-left:17px;max-width:115ch}footer li{margin-bottom:4px}
tr{break-inside:avoid}
@media(max-width:760px){
body{padding:14px 14px 28px;font-size:14px}
.panes{grid-template-columns:minmax(0,1fr);gap:22px}
.panes th,.panes td{padding:7px 5px}
.matches th:nth-child(1){width:35%}.matches th:nth-child(2){width:25%}
.review,.review tbody{display:block}
.review thead{display:none}
.review tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border-bottom:1px solid var(--rule);padding:8px 0}
.review th,.review td{border:0;padding:5px 6px}
.review .entity,.review .finding,.review .more{width:auto;grid-column:1/-1}
.review .entity{order:-2;font-size:15px}.review .finding{order:-1}
.review .num{text-align:left}
.review .num::before{content:attr(data-label);display:block;color:var(--muted);font-size:12px;line-height:1.3;white-space:normal}
.review .matches{display:table}.review .matches thead{display:table-header-group}.review .matches tbody{display:table-row-group}
.review .matches tr{display:table-row}.review .matches th,.review .matches td{border-bottom:1px solid var(--line)}
.review .matches .num{text-align:right}.review .matches .num::before{content:none}
}
@media print{body{max-width:none;padding:0;font-size:9pt}thead th,.selected{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""

# Column heading, entity field and the parent fields shown beneath its name.
REPORT_ENTITIES = {
    "negative-keyword-guard": ("Search term", "term", ("campaign", "group")),
    "google-ads-audit": ("Campaign", "campaign", ()),
    "pmax-product-audit": ("Product", "sku", ("campaign",)),
    "meta-ads-audit": ("Ad set", "group", ("campaign",)),
    "meta-creative-fatigue": ("Ad", "ad", ("campaign", "group")),
    "ads-scaling-advisor": ("Campaign", "campaign", ()),
}


def escape(value):
    return html.escape(str(value))


def count(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".") if x is not None else "n/a"


def date_range(start, end):
    return f"{start.day} {start:%b %Y} to {end.day} {end:%b %Y}"


def outcome_name(args):
    name = args.event_column or next(iter(args.scopes["events header"]))
    return name[:1].upper() + name[1:]


def entity_name(args, finding):
    """Return the entity's own name and the context needed to locate it."""
    if not finding.item.rows:
        return finding.item.name, ""
    _, key, parents = REPORT_ENTITIES[args.kind]
    fields = finding.item.fields
    code = fields.get("sku" if key == "sku" else key + "_id", "")
    name = fields.get("product" if key == "sku" else key) or code
    if key == "term" and args.scope == "campaign":
        parents = ("campaign",)
    context = [fields.get(p) or fields.get(p + "_id", "") for p in parents]
    if code and code != name:
        context.append(f"ID {code}")
    return name, " / ".join(part for part in context if part)


def compared(label, finding, measure, fmt):
    """Build a numeric cell with the prior-period figure beneath the current one."""
    current = fmt(measure(finding.item)) if finding.item.rows else "Absent"
    prior = fmt(measure(finding.before)) if finding.before else ""
    return label, current, prior, ""


def change(label, value, fmt, detail="", higher_is_worse=True):
    """Build a signed cell, colored by whether the movement helps or hurts."""
    if value is None:
        return label, "n/a", detail, ""
    # Drop floating-point residue so an unchanged figure has no sign or color.
    value = round(value, 6)
    if not value:
        return label, fmt(0).lstrip("+"), detail, ""
    text = fmt(value)
    tone = "worse" if (value > 0) == higher_is_worse else "better"
    return label, text, detail, tone


def signed_amount(x):
    return f"{x:+,.2f}"


def signed_pct(x):
    return f"{x:+.1%}"


def cost_per_click(stats):
    return divide(stats.spend, stats.clicks)


def bridge_cell(label, finding, effect, measure, fmt):
    rates = fmt(measure(finding.item))
    if finding.before:
        rates = f"{fmt(measure(finding.before))} → {rates}"
    return change(label, finding.extra.get(effect), signed_amount, rates)


def negative_cells(args, f):
    extra = f.extra
    return [
        (f"Cost, {args.days} days", amount(f.item.spend), "", ""),
        (f"Conv., {args.days} days", count(f.item.conversions), "", ""),
        ("Exact conv. blocked", count(extra["Exact events"]), "", ""),
        ("Phrase conv. blocked", count(extra["Phrase events"]), "", ""),
        ("Broad conv. blocked", count(extra["Broad events"]), "", ""),
        ("Phrase value blocked", amount(extra["Phrase value"]), "", ""),
        ("Broad value blocked", amount(extra["Broad value"]), "", ""),
    ]


def google_cells(args, f):
    return [
        compared("Cost", f, lambda s: s.spend, amount),
        compared(outcome_name(args), f, lambda s: s.conversions, count),
        compared("CPA", f, lambda s: s.cpa, amount),
        change("Effect on account CPA", f.extra["CPA contribution"], signed_amount),
        compared("Avg. CPC", f, cost_per_click, amount),
        compared("Conv. rate", f, lambda s: s.cvr, pct),
        ("Lost IS (budget)", pct(f.extra.get("Lost budget")), "", ""),
        ("Lost IS (rank)", pct(f.extra.get("Lost rank")), "", ""),
    ]


def pmax_cells(args, f):
    stock = f.item.fields.get("inventory") or "n/a"
    return [
        compared("Cost", f, lambda s: s.spend, amount),
        compared("Clicks", f, lambda s: s.clicks, count),
        compared(outcome_name(args), f, lambda s: s.conversions, count),
        compared("CPA", f, lambda s: s.cpa, amount),
        compared("Conv. rate", f, lambda s: s.cvr, pct),
        ("Availability", stock, "", ""),
    ]


def meta_cells(args, f):
    prior_cpa = amount(f.before.cpa) if f.before else "n/a"
    return [
        compared("Amount spent", f, lambda s: s.spend, amount),
        compared(outcome_name(args), f, lambda s: s.conversions, count),
        ("Prior CPA", prior_cpa, "", ""),
        bridge_cell("CPM effect", f, "CPM effect", lambda s: s.cpm, amount),
        bridge_cell("Link CTR effect", f, "Link CTR effect", lambda s: s.ctr, pct),
        bridge_cell(
            "Events per click effect", f, "Events/click effect", lambda s: s.cvr, pct
        ),
        ("Current CPA", amount(f.item.cpa), "", "strong"),
    ]


def fatigue_cells(args, f):
    return [
        compared("Amount spent", f, lambda s: s.spend, amount),
        compared("Impressions", f, lambda s: s.impressions, count),
        compared("Frequency", f, lambda s: s.fields.get("freq"), amount),
        compared("Link CTR", f, lambda s: s.ctr, pct),
        change("CTR change", f.extra["CTR change"], signed_pct, higher_is_worse=False),
        compared(outcome_name(args), f, lambda s: s.conversions, count),
        compared("CPA", f, lambda s: s.cpa, amount),
        change("CPA change", f.extra["CPA change"], signed_pct),
    ]


def scaling_cells(args, f):
    budget = f.extra["Current daily budget"]
    extra = f.extra["Extra per day"]
    return [
        ("Daily budget", amount(budget), "", ""),
        ("Extra per day", signed_amount(extra) if extra else "0.00", "", "strong"),
        ("Test budget", amount(f.extra["Test daily budget"]), "", ""),
        ("Pacing", pct(divide(f.item.spend / args.days, budget)), "", ""),
        compared(outcome_name(args), f, lambda s: s.conversions, count),
        compared("CPA", f, lambda s: s.cpa, amount),
        compared("ROAS", f, lambda s: s.roas, amount),
        ("ROAS at 20% less value", amount(f.extra["Downside ROAS"]), "", ""),
    ]


REPORT_CELLS = {
    "negative-keyword-guard": negative_cells,
    "google-ads-audit": google_cells,
    "pmax-product-audit": pmax_cells,
    "meta-ads-audit": meta_cells,
    "meta-creative-fatigue": fatigue_cells,
    "ads-scaling-advisor": scaling_cells,
}


def match_table(matches):
    blocked_by = {
        "Exact": "Exact, phrase, broad",
        "Phrase": "Phrase, broad",
        "Broad": "Broad",
    }
    lines = "".join(
        f"<tr><td>{escape(term)}</td><td>{blocked_by[kind]}</td>"
        f'<td class="num">{count(conversions)}</td><td class="num">{amount(value)}</td></tr>'
        for term, kind, conversions, value in matches
    )
    return f"""<table class="matches"><thead><tr><th scope="col">Search term</th>
<th scope="col">Blocked by</th><th scope="col" class="num">Conv.</th>
<th scope="col" class="num">Conv. value</th></tr></thead><tbody>{lines}</tbody></table>"""


def exposure_sentence(args, finding):
    extra = finding.extra
    recent = (
        f"{amount(finding.item.spend)} {args.currency} spent in {args.days} days, "
        f"{count(finding.item.conversions)} conversions."
    )
    if extra["Broad events"] is None:
        return finding.evidence
    if not extra["Broad events"]:
        return f"{recent} No converting search terms matched in {args.history_days} days of history."
    kind = "Phrase" if extra["Phrase events"] else "Broad"
    exposed = f"{count(extra[kind + ' events'])} conversions"
    if extra[kind + " value"] is not None:
        exposed += f" worth {amount(extra[kind + ' value'])} {args.currency}"
    return (
        f"{recent} A {kind.lower()} match negative would have blocked "
        f"{exposed} over {args.history_days} days."
    )


def negative_lead(args, finding):
    """Show the first term's recent cost beside the history a negative would block."""
    name, context = entity_name(args, finding)
    x, extra = finding.item, finding.extra
    term = clean(name)
    notation = {"Exact": f"[{term}]", "Phrase": f'"{term}"', "Broad": term}
    exposure = "".join(
        f'<tr><td>{kind} <span class="muted">{escape(text)}</span></td><td></td>'
        f'<td class="num strong">{count(extra[kind + " events"])}</td>'
        f'<td class="num strong">{amount(extra[kind + " value"])}</td></tr>'
        for kind, text in notation.items()
    )
    matches = finding.matches
    if matches:
        listing = match_table(matches[:8])
        if len(matches) > 8:
            listing += (
                f"<details><summary>{len(matches) - 8} more search terms</summary>"
                f"{match_table(matches[8:])}</details>"
            )
    elif extra["Broad events"] == 0:
        listing = "<p>No converting search terms matched.</p>"
    else:
        listing = "<p>Matching search terms are unavailable for this history.</p>"
    return f"""<section class="lead"><h2>{escape(name)}</h2><span class="context">{escape(context)}</span>
<p class="result">{escape(exposure_sentence(args, finding))}</p>
<p><b>{escape(finding.decision)}.</b> {escape(finding.action)}</p>
<div class="panes"><div><h3>Recent cost and negative match exposure</h3>
<table><thead><tr><th scope="col">Period and match type</th><th scope="col" class="num">Cost</th>
<th scope="col" class="num">Conv.</th><th scope="col" class="num">Conv. value</th></tr></thead><tbody>
<tr class="period"><th colspan="4" scope="colgroup">Last {args.days} days, this search term</th></tr>
<tr><td>{escape(name)}</td><td class="num strong">{amount(x.spend)}</td>
<td class="num strong">{count(x.conversions)}</td><td class="num strong">{amount(x.value)}</td></tr>
<tr class="period"><th colspan="4" scope="colgroup">Last {args.history_days} days, blocked if added as a negative</th></tr>
{exposure}</tbody></table></div>
<div><h3>Converting search terms it would block, last {args.history_days} days</h3>{listing}</div></div></section>"""


def review_row(args, finding, selected):
    name, context = entity_name(args, finding)
    cells = "".join(
        f'<td class="num {tone}" data-label="{escape(label)}">{escape(value)}'
        + (f'<span class="prior">{escape(detail)}</span>' if detail else "")
        + "</td>"
        for label, value, detail, tone in REPORT_CELLS[args.kind](args, finding)
    )
    note = ""
    screen = money_screen(finding.item, args)
    if screen and screen[1] in finding.evidence:
        note = screen[1]
    elif finding.extra.get("Recent conflicts outside history"):
        note = finding.evidence
    if note:
        note = f'<span class="note">{escape(note)}</span>'
    row_class = ' class="selected"' if selected else ""
    return f"""<tr{row_class}><th scope="row" class="entity" title="{escape(finding.item.name)}">{escape(name)}<span class="context">{escape(context)}</span></th>
{cells}<td class="finding"><b>{escape(finding.decision)}</b>{escape(finding.action)}{note}</td></tr>"""


def review_table(args, rows):
    negative = args.kind == "negative-keyword-guard"
    columns = REPORT_CELLS[args.kind](args, rows[0])
    headings = "".join(
        f'<th scope="col" class="num">{escape(label)}</th>' for label, *_ in columns
    )
    body = []
    for position, finding in enumerate(rows):
        selected = negative and position == 0
        body.append(review_row(args, finding, selected))
        matches = finding.matches
        if matches and not selected:
            noun = "term" if len(matches) == 1 else "terms"
            body.append(
                f'<tr><td class="more" colspan="{len(columns) + 2}"><details>'
                f"<summary>{len(matches)} converting search {noun} matching {escape(entity_name(args, finding)[0])}</summary>"
                f"{match_table(matches)}</details></td></tr>"
            )
    return f"""<table class="review"><thead><tr><th scope="col" class="entity">{REPORT_ENTITIES[args.kind][0]}</th>
{headings}<th scope="col" class="finding">Finding and next step</th></tr></thead><tbody>{"".join(body)}</tbody></table>"""


def render_html(args, rows, summary):
    negative = args.kind == "negative-keyword-guard"
    scope = [date_range(*period(args))]
    if args.comparison:
        label = "History" if negative else "Compared with"
        scope.append(f"{label} {date_range(*period(args, True))}")
    scope += [f"Outcome: {outcome_name(args)}", args.context]
    scope_line = "".join(f"<span>{escape(v)}</span>" for v in scope)
    totals = "".join(
        f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>"
        for k, v in summary.items()
    )
    if rows:
        hint = ""
        if negative:
            hint = f"Blocked figures cover {args.history_days} days. Match types overlap, so do not add them."
        elif args.comparison and args.kind == "meta-ads-audit":
            hint = "Prior CPA plus the three effects equals current CPA. Smaller figures show the prior period."
        elif args.comparison:
            hint = "Smaller figures show the prior period."
        lead = negative_lead(args, rows[0]) if negative else ""
        content = f"""{lead}<section><div class="section"><h2>Review list</h2><span class="muted">{hint}</span></div>
{review_table(args, rows)}</section>"""
    else:
        content = "<p>No rows met the selection rules. See data and method below.</p>"
    notes = "".join(f"<li>{escape(v)}</li>" for v in args.notes)
    source = "Sample data" if args.demo else "Exported report data"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(args.title)}</title><style>{REPORT_CSS}</style></head><body>
<header><div class="top"><h1>{escape(args.title)}</h1><span><b>{source}</b> <span class="muted">/ {escape(args.currency)} / Read only / AdSteward</span></span></div>
<div class="scope">{scope_line}</div></header>
<dl class="totals">{totals}</dl>
<main>{content}</main>
<footer><h2>Data and method</h2><ul>{notes}</ul></footer></body></html>"""


def safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "@", "+", "-")):
        return "'" + value
    if isinstance(value, float):
        return round(value, 6)
    return value


def save(args, rows, summary):
    out = args.out
    if out.exists():
        raise ValueError("Choose a new --out folder to keep earlier reviews intact.")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=out.parent))
    try:
        (tmp / "report.html").write_text(
            render_html(args, rows, summary), encoding="utf-8"
        )
        records = [r.record() for r in rows]
        headers = list(dict.fromkeys(k for row in records for k in row)) or [
            "Decision",
            "Evidence",
        ]
        cells = [headers] + [[safe(row.get(k)) for k in headers] for row in records]
        with (tmp / "review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(cells)
        if args.xlsx:
            try:
                from openpyxl import Workbook
                from openpyxl.styles import Alignment, Font, PatternFill
                from openpyxl.utils import get_column_letter
            except ImportError as exc:
                raise ValueError(
                    "--xlsx needs openpyxl. Omit this flag for HTML and CSV."
                ) from exc
            book = Workbook()
            sheet = book.active
            sheet.title = "Review"
            for line in cells:
                sheet.append(line)
            sheet.freeze_panes = "D2"
            sheet.auto_filter.ref = sheet.dimensions
            for i, header in enumerate(headers, 1):
                sheet.column_dimensions[get_column_letter(i)].width = (
                    [12, 24, 38, 64, 58][i - 1] if i <= 5 else max(16, len(header) + 4)
                )
            coverage = book.create_sheet("Coverage")
            coverage.append(["Review", args.title])
            for k, v in summary.items():
                coverage.append([k, safe(v)])
            for line in args.notes:
                coverage.append(["Note", safe(line)])
            coverage.column_dimensions["A"].width = 24
            coverage.column_dimensions["B"].width = 98
            for ws in book:
                for cell in ws[1]:
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.fill = PatternFill("solid", fgColor="103C38")
                for line in ws.iter_rows(min_row=2):
                    for cell in line:
                        cell.alignment = Alignment(wrap_text=True, vertical="top")
            book.save(tmp / "review.xlsx")
        os.rename(tmp, out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def print_query_summary(rows, args):
    """Only fixed labels, row numbers and metrics cross into the agent session."""
    print(f"Scope: {args.scope} | candidates: {len(rows)} | showing up to 5")
    for row in rows[:5]:
        events = " / ".join(
            count(row.extra[k + " events"]) for k in ("Exact", "Phrase", "Broad")
        )
        print(
            f"Current row {row.item.rows[0]} ({len(row.item.rows)} input rows) | "
            f"{row.decision} | {args.days}d cost {amount(row.item.spend)}, "
            f"events {count(row.item.conversions)} | {args.history_days}d "
            f"exact / phrase / broad events {events} | "
            f"phrase value {amount(row.extra['Phrase value'])}"
        )
    print("Local details: report.html and review.csv")


def load_review(kind, title, level, required, demo, argv=None):
    p = argparse.ArgumentParser(description=title)
    p.add_argument("current", type=Path, nargs="?")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--xlsx", action="store_true")
    p.add_argument(
        "--end",
        type=date.fromisoformat,
        help="Last included account-local date, YYYY-MM-DD",
    )
    p.add_argument("--days", type=int, default=7)
    p.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="Account-local date on which reports were exported",
    )
    p.add_argument(
        "--lag", type=int, help="Complete days excluded after the reporting window"
    )
    p.add_argument(
        "--verified",
        action="store_true",
        help="Event definition, tracking and attribution verified",
    )
    p.add_argument("--currency", help="ISO currency code")
    p.add_argument("--event-column")
    p.add_argument("--value-column")
    p.add_argument(
        "--blank-zero",
        action="store_true",
        help="Confirmed blank outcome counts mean zero",
    )
    p.add_argument("--decimal-comma", action="store_true")
    p.add_argument("--cpa", type=float, help="Target cost per selected event")
    negative = level == "term"
    scaling = kind == "ads-scaling-advisor"
    optional_budget = kind == "weekly-google"
    p.add_argument(
        "--history" if negative else "--previous", dest="comparison", type=Path
    )
    p.set_defaults(scope="group", daily=False)
    if kind.startswith("weekly-"):
        p.add_argument(
            "--daily",
            action="store_true",
            help="Split one daily export into up to nine complete weeks ending on --end.",
        )
    if negative:
        p.add_argument(
            "--agent-summary",
            action="store_true",
            help="Keep search terms and other free text out of console output.",
        )
        p.add_argument("--scope", choices=["group", "campaign"], default="group")
        p.add_argument("--history-days", type=int, default=90)
        p.add_argument(
            "--protect",
            action="append",
            default=[],
            help="Protected brand or phrase. Repeat as needed.",
        )
        p.add_argument("--min-spend", type=float, default=0)
        p.add_argument(
            "--candidate",
            action="append",
            default=[],
            help="Selected literal term in current report",
        )
    if scaling or optional_budget:
        p.add_argument("--roas", type=float)
        p.add_argument(
            "--headroom",
            type=float,
            help="Total extra daily budget available across this file",
        )
        p.add_argument(
            "--step", type=float, default=10, help="Test increment, percent (max 20)"
        )
        p.add_argument("--min-events", type=int, default=10)
    args = p.parse_args(argv)
    args.kind = kind
    args.title = title
    args.meta = kind.startswith("meta-") or kind == "weekly-meta"
    args.scopes = defaultdict(set)
    args.positives = defaultdict(set)
    args.filled = 0
    args.notes = []
    args.weeks = []
    args.history_gap = None
    if args.daily and (args.comparison or args.days != 7):
        p.error("Use --daily with one export and seven-day windows. Omit --previous.")
    if args.demo:
        if args.current or args.comparison:
            p.error("Run --demo separately from your own files.")
        # The combined skill namespaces each module's own example exports.
        sample = "meta-creative-fatigue" if kind == "weekly-meta" else kind
        if args.daily:
            sample = "meta-daily" if args.meta else "google-daily"
        examples = ASSETS / sample if (ASSETS / sample).is_dir() else ASSETS
        args.current = examples / "current.csv"
        if not args.daily:
            args.comparison = examples / ("history.csv" if negative else "previous.csv")
        if args.end and args.end != date(2026, 5, 28):
            p.error(
                "The example exports end on 2026-05-28. Use --as-of to change the review date."
            )
        args.end = date(2026, 5, 28)
        args.as_of = args.as_of or date(2026, 6, 5)
        if args.lag is None:
            args.lag = 7
        args.verified = True
        args.currency = "USD"
        args.days = 7
        if args.cpa is None:
            args.cpa = 40
        for option, value in demo.items():
            if option not in ("roas", "headroom") or getattr(args, option) is None:
                setattr(args, option, value)
    if not args.current or not args.end:
        p.error("Supply a current CSV and --end YYYY-MM-DD, or --demo.")
    if not 1 <= args.days <= 366 or (args.lag is not None and args.lag < 0):
        p.error("Check --days and --lag.")
    if args.as_of and args.as_of <= args.end:
        p.error("Use complete days before --as-of.")
    if args.cpa is not None and not 0 < args.cpa < 1e12:
        p.error("Use a positive finite target CPA.")
    if negative and (
        not args.days <= args.history_days <= 366 or not 0 <= args.min_spend < 1e12
    ):
        p.error("History must cover the current window. Check the spend floor.")
    if scaling or (
        optional_budget and (args.roas is not None or args.headroom is not None)
    ):
        if (
            not args.roas
            or not 0 < args.roas < 1e6
            or args.headroom is None
            or not 0 <= args.headroom < 1e12
        ):
            p.error(
                "Supply a positive --roas and a nonnegative --headroom in account currency per day."
            )
        if not 0 < args.step <= 20 or args.min_events < 2:
            p.error("Use a step in (0, 20] and at least two events.")
    args.mature = bool(
        args.verified
        and args.as_of
        and args.lag is not None
        and (args.as_of - args.end).days > args.lag
    )
    args.context = (
        "Tracking verified · lag cleared"
        if args.mature
        else "Provisional · confirm tracking and lag"
    )
    args.notes.append(
        f"{args.context}. Export date {args.as_of or 'unknown'}, lag {args.lag if args.lag is not None else 'unknown'} days. Target CPA {amount(args.cpa)}."
    )
    try:
        current = read(args.current, args, level, required)
        before = args.weeks[1] if args.daily else {}
        if args.comparison:
            if args.current.samefile(args.comparison):
                raise ValueError("Provide two distinct exports.")
            before = read(args.comparison, args, level, required, True)
        for k, values in args.scopes.items():
            if len(values) > 1:
                raise ValueError(
                    f"Mixed {k}. Use one account, currency, platform, measurement basis and identical headers."
                )
        currency = next(iter(args.scopes["currency"]), None)
        args.currency = (args.currency or currency or "").upper()
        if not re.fullmatch(r"[A-Z]{3}", args.currency) or (
            currency and currency != args.currency
        ):
            raise ValueError("Specify a matching --currency ISO code, for example USD.")
        symbol = next(iter(args.scopes["symbol"]), None)

        if (
            symbol
            and args.currency
            not in {
                "€": "EUR",
                "£": "GBP",
                "₹": "INR",
                "¥": "CNY JPY",
                "$": "USD AUD CAD HKD NZD SGD TWD MXN BRL ARS CLP COP",
            }[symbol].split()
        ):
            raise ValueError("Currency symbol conflicts with report.")
        if before and current.keys().isdisjoint(before.keys()) and not negative:
            raise ValueError("No matching entities. Verify account and stable IDs.")
        if not args.scopes["account"]:
            args.notes.append(
                "No account field. Confirm both files belong to one account."
            )
        if args.filled:
            args.notes.append(
                f"{args.filled} missing outcome cells interpreted as zero by request."
            )
        if not before:
            args.notes.append("Single window only. No historical comparison available.")
        args.notes.append(
            f"Account: {next(iter(args.scopes['account']), 'unspecified')}. Currency: {args.currency}. Outcome: {next(iter(args.scopes['events header']))}. Value: {next(iter(args.scopes['value header']), 'unverified')}."
        )
        args.notes.append(
            "Periods supplied by the operator. Check export filters, date coverage and event definition. Row references include the preamble and header."
        )
        return args, current, before
    except (ValueError, OSError, csv.Error, OverflowError) as exc:
        if negative and args.agent_summary:
            p.error(
                "Review failed. Check file paths, output folder, headers, dates and number formats locally."
            )
        p.error(str(exc))


def write_review(args, current, before, analyze):
    rows, custom = analyze(current, before, args)
    rows.sort(key=lambda f: (f.priority, -f.item.spend, f.item.name))
    spend, events, cpa = overview(current.values())
    summary = {
        "Spend": amount(spend),
        "Events": count(events),
        "Blended CPA": amount(cpa),
        **custom,
    }
    save(args, rows, summary)
    return rows, summary


def run(kind, title, level, required, demo, analyze):
    args, current, before = load_review(kind, title, level, required, demo)
    try:
        rows, summary = write_review(args, current, before, analyze)
        print(title, "|", args.currency, "|", args.context)
        print(" | ".join(f"{k} {v}" for k, v in summary.items()))
        if level == "term" and args.agent_summary:
            print_query_summary(rows, args)
            return
        for row in rows[:5]:
            print(f"{row.decision}: {row.item.name} — {row.evidence}")
        print("Saved", args.out)
    except (ValueError, OSError, csv.Error, OverflowError) as exc:
        message = str(exc)
        if level == "term" and args.agent_summary:
            message = (
                "Review failed. Check the local output directory and file permissions."
            )
        argparse.ArgumentParser(description=title).error(message)
