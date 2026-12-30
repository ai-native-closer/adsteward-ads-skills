"""Read one buyer-selected exclusion summary. No CSV, account or report access."""

import argparse
import json
import math
import re
from datetime import date
from pathlib import Path

DECISIONS = (
    "Already excluded",
    "Protect",
    "Coverage gap",
    "Wider match risk",
    "Hold",
    "Exact review",
)
EXPOSURE = ("exact_events", "phrase_events", "broad_events")
VALUES = ("exact_value", "phrase_value", "broad_value")
METRICS = (*EXPOSURE, *VALUES)


def require(condition):
    if not condition:
        raise ValueError("Invalid exclusion summary")


def quantity(value):
    return type(value) in (int, float) and 0 <= value and math.isfinite(value)


def validate(data):
    require(
        isinstance(data, dict)
        and data.keys()
        == {
            "demo",
            "outcome",
            "scope",
            "currency",
            "end",
            "days",
            "history_days",
            "mature",
            "total_candidates",
            "candidates",
        }
    )
    require(type(data["demo"]) is bool and type(data["mature"]) is bool)
    require(data["outcome"] in ("purchases", "conversions", "custom"))
    require(data["scope"] in ("group", "campaign"))
    require(re.fullmatch("[A-Z]{3}", data["currency"]))
    require(date.fromisoformat(data["end"]).isoformat() == data["end"])
    days, history = data["days"], data["history_days"]
    require(type(days) is int and 1 <= days <= 366)
    require(history is None or (type(history) is int and days <= history <= 366))
    total = data["total_candidates"]
    rows = data["candidates"]
    require(type(total) is int and total >= 0)
    require(isinstance(rows, list) and len(rows) == min(total, 5))
    for row in rows:
        require(
            isinstance(row, dict)
            and row.keys()
            == {
                "row",
                "input_rows",
                "decision",
                "cost",
                "events",
                *METRICS,
            }
        )
        require(type(row["row"]) is int and row["row"] > 0)
        require(type(row["input_rows"]) is int and row["input_rows"] > 0)
        require(row["decision"] in DECISIONS)
        require(quantity(row["cost"]) and quantity(row["events"]))
        require(all(row[k] is None or quantity(row[k]) for k in METRICS))
        if history is None or row["exact_events"] is None:
            require(all(row[k] is None for k in METRICS))
        else:
            require(row["exact_events"] <= row["phrase_events"] <= row["broad_events"])
        if row["decision"] == "Exact review":
            require(data["mature"] and row["events"] == 0 and row["broad_events"] == 0)


def render(data):
    """Validate the entire summary before exposing even the first row."""
    validate(data)
    source = "Sample" if data["demo"] else "Export"
    status = "Tracking verified · lag cleared" if data["mature"] else "Provisional"
    history = data["history_days"]
    baseline = f"{history}d" if history else "No history"
    lines = [
        f"{source} ending {data['end']} | {data['currency']} | {data['outcome']} | {status}",
        f"Scope: {data['scope']} | candidates: {data['total_candidates']} | showing up to 5",
    ]
    for row in data["candidates"]:
        events = " / ".join(
            f"{row[k]:g}" if row[k] is not None else "n/a" for k in EXPOSURE
        )
        values = " / ".join(
            f"{row[k]:,.2f}" if row[k] is not None else "n/a" for k in VALUES
        )
        lines.append(
            f"Current row {row['row']} ({row['input_rows']} input rows) | "
            f"{row['decision']} | {data['days']}d cost {row['cost']:,.2f}, "
            f"events {row['events']:g} | {baseline} exact / phrase / broad events "
            f"{events} | values {values}"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    path = parser.parse_args().summary
    try:
        require(path.suffix == ".json" and path.is_file())
        with path.open("rb") as stream:
            body = stream.read(8193)
        require(len(body) <= 8192)
        print(render(json.loads(body)))
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        parser.error(
            "Invalid summary. Select a fresh agent-summary.json from a local review."
        )


if __name__ == "__main__":
    main()
