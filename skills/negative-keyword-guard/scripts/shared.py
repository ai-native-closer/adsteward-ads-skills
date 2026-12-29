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
    "platform": ["platform name", "ad platform"],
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
            grain = (key, detail, day)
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


def render_html(args, rows, summary):
    esc = lambda v: html.escape(str(v))
    cards = []
    for f in rows:
        stats = f.item
        totals = (
            f"{amount(stats.spend)}<small>{stats.conversions:g} events</small>"
            if stats.rows
            else "Absent"
        )
        cards.append(f"""<article data-priority="{f.priority}">
        <div><b>{esc(f.decision)}</b><h2>{esc(stats.name)}</h2></div>
        <div><p>{esc(f.evidence)}</p><strong>{esc(f.action)}</strong></div>
        <div class="num">{totals}</div></article>""")
    stats = "".join(
        f"<div><small>{esc(k)}</small><em>{esc(v)}</em></div>"
        for k, v in summary.items()
    )
    notes = "".join(f"<li>{esc(v)}</li>" for v in args.notes)
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{esc(args.title)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:1200px;padding:38px;background:#f6f6f0;color:#18312f;font:17px/1.48 system-ui,sans-serif}}
header,section,article{{display:grid;gap:22px;align-items:start}}header{{grid-template-columns:1fr auto;font-weight:650}}
h1{{font-size:clamp(28px,4vw,48px);line-height:1.1;letter-spacing:-.045em;margin:36px 0 22px}}
section{{grid-template-columns:repeat(4,1fr);background:#103c38;color:#fff;padding:22px 26px;border-radius:12px;margin:15px 0 20px}}
em{{display:block;font:600 27px/1.45 system-ui;font-variant-numeric:tabular-nums}}small{{display:block;font-size:14px;font-weight:450;opacity:.86}}
article{{background:#fff;border:1px solid #dce1d9;border-radius:11px;padding:20px;grid-template-columns:1.1fr 2fr .56fr;margin:10px 0;break-inside:avoid;overflow-wrap:anywhere}}
b{{color:#11644e;font-size:14px;letter-spacing:.06em;text-transform:uppercase}}[data-priority="1"] b{{color:#a73e1f}}
h2{{font-size:18px;line-height:1.4;margin:7px 0 0}}p{{margin:0 0 8px}}strong{{font-weight:600;color:#114f46}}.num{{font-weight:650;text-align:right;font-variant-numeric:tabular-nums}}footer{{margin-top:26px;font-size:14px}}
@media(max-width:750px){{body{{padding:17px}}article{{grid-template-columns:1fr;gap:10px}}.num{{text-align:left}}section{{grid-template-columns:1fr 1fr}}}}
@media print{{body{{padding:0;font-size:11pt}}section{{color:#17312e;border:1px solid}}}}
</style><header><span>AdSteward / Paid media</span><span>{"Sample data · " if args.demo else ""}{esc(args.currency)} · Read only</span></header>
<h1>{esc(args.title)}</h1>
{period(args)[0]} – {args.end} · {esc(args.event_column or next(iter(args.scopes["events header"])))} · {esc(args.context)}
<section>{stats}</section>
<small>Review queue · Spend and events at right refer to the current period</small>
{"".join(cards) or "<p>No rows met the selection rules. See coverage below.</p>"}
<footer><strong>Coverage and assumptions</strong><ul>{notes}</ul></footer></html>"""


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


def run(kind, title, level, required, demo, analyze):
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
    p.add_argument(
        "--history" if negative else "--previous", dest="comparison", type=Path
    )
    p.set_defaults(scope="group")
    if negative:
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
    if scaling:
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
    args = p.parse_args()
    args.kind = kind
    args.title = title
    args.meta = kind.startswith("meta-")
    args.scopes = defaultdict(set)
    args.positives = defaultdict(set)
    args.filled = 0
    args.notes = []
    if args.demo:
        if args.current or args.comparison:
            p.error("Run --demo separately from your own files.")
        args.current = ASSETS / "current.csv"
        args.comparison = ASSETS / ("history.csv" if negative else "previous.csv")
        args.end = date(2026, 5, 28)
        args.as_of = date(2026, 6, 5)
        args.lag = 7
        args.verified = True
        args.currency = "USD"
        args.days = 7
        args.cpa = 40
        vars(args).update(demo)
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
    if scaling:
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
        before = {}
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
        if not args.comparison:
            args.notes.append("Single window only. No historical comparison available.")
        args.notes.append(
            f"Account: {next(iter(args.scopes['account']), 'unspecified')}. Currency: {args.currency}. Outcome: {next(iter(args.scopes['events header']))}. Value: {next(iter(args.scopes['value header']), 'unverified')}."
        )
        args.notes.append(
            "Periods supplied by the operator. Check export filters, date coverage and event definition. Row references include the preamble and header."
        )
        rows, custom = analyze(current, before, args)
        rows.sort(key=lambda f: (f.priority, -f.item.spend, f.item.name))
        spend, events, cpa = overview(current.values())
        summary = {
            "Spend": amount(spend),
            "Events": f"{events:,.2f}".rstrip("0").rstrip("."),
            "Blended CPA": amount(cpa),
            **custom,
        }
        save(args, rows, summary)
        print(title, "|", args.currency, "|", args.context)
        print(" | ".join(f"{k} {v}" for k, v in summary.items()))
        for row in rows[:5]:
            print(f"{row.decision}: {row.item.name} — {row.evidence}")
        print("Saved", args.out)
    except (ValueError, OSError, csv.Error, OverflowError) as exc:
        p.error(str(exc))
