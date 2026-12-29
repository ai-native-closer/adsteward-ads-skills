"""Validate read-only AdSteward MCP calls and project just the reporting fields."""

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

from economics import ZERO, day, money

GOOGLE = "get_google_performance_breakdown"
META = "get_meta_ad_performance"
META_EVENTS = {
    "omni_purchase",
    "purchase",
    "offsite_conversion.fb_pixel_purchase",
    "onsite_web_purchase",
    "lead",
    "onsite_conversion.lead_grouped",
    "offsite_conversion.fb_pixel_lead",
    "complete_registration",
    "offsite_conversion.fb_pixel_complete_registration",
}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,30}", value):
        raise ValueError("Use complete numeric IDs as text.")
    return value


def account(platform, value):
    if platform == "meta":
        return identifier(value.removeprefix("act_"))
    if not re.fullmatch(r"(?:[0-9]{10}|[0-9]{3}-[0-9]{3}-[0-9]{4})", value):
        raise ValueError("Supply the 10-digit Google customer ID.")
    return value.replace("-", "")


def request(args, first, last, campaign=None):
    params = {"ad_account_id": args.account, "since": str(first), "until": str(last)}
    if args.platform == "google":
        daily = args.command == "experiment"
        params.update(
            dimension="date" if daily else "campaign",
            conversion_basis=args.event,
            compare_previous=False,
            include_impression_share=not daily,
            limit=500,
        )
        if campaign:
            params["campaign_ids"] = [campaign]
        return {"tool": GOOGLE, "arguments": params}
    params["limit"] = 200
    if campaign:
        params["campaign_id"] = campaign
    return {"tool": META, "arguments": params}


def number(row, key):
    return money(str(row[key]), key)


def check_total(rows, field, expected):
    actual = sum((number(row, field) for row in rows), ZERO)
    # The Google connector rounds each displayed row and the total independently.
    tolerance = (
        ZERO
        if field in ("impressions", "clicks")
        else Decimal("0.005") * (len(rows) + 1)
    )
    if abs(actual - expected) > tolerance:
        raise ValueError(
            f"Reported {field} does not reconcile. Check filters and coverage."
        )


def check_response(call, response):
    if response.get("isError"):
        raise ValueError("The connected read failed. Check access and retry that read.")
    data = response.get("structuredContent", response)
    if data.get("result") != "ok" or data.get("error"):
        raise ValueError("Use a successful structured AdSteward response.")
    params = call["arguments"]
    google = call["tool"] == GOOGLE
    platform = "google" if google else "meta"
    if (
        data.get("platform", platform) != platform
        or account(platform, data["ad_account_id"]) != params["ad_account_id"]
    ):
        raise ValueError("Connected account or platform mismatch.")
    if not re.fullmatch("[A-Z]{3}", data["currency"]):
        raise ValueError("Expected an ISO account currency.")
    period = {key: params[key] for key in ("since", "until")}
    if data["period"] != period:
        raise ValueError("Response dates differ from the requested window.")
    rows = data["rows"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("No delivered rows. Recheck scope before comparing.")
    if (
        data.get("truncated")
        or data.get("next_offset") is not None
        or data.get("offset")
        or data.get("has_more")
        or type(data["total_rows"]) is not int
        or len(rows) != data["total_rows"]
        or len(rows) > params["limit"]
    ):
        raise ValueError(
            "Incomplete or ranked subset. Narrow both periods to one campaign or use a complete export."
        )
    if google:
        if (
            data["dimension"] != params["dimension"]
            or data["conversion_basis"] != params["conversion_basis"]
        ):
            raise ValueError("Wrong Google dimension or conversion basis.")
        if params["conversion_basis"] == "purchase" and any(
            "impression share" not in note.lower() for note in data.get("notes", [])
        ):
            raise ValueError(
                "Check the Google purchase basis and any secondary conversion fallback before comparing."
            )
        fields = ["spend", "impressions", "clicks"]
        fields.extend(
            ("purchases", "purchase_value")
            if params["conversion_basis"] == "purchase"
            else ("conversions",)
        )
        for field in fields:
            check_total(rows, field, number(data["totals"], field))
        if params["dimension"] == "date":
            keys = [day(r["date"]) for r in rows]
            if min(keys) < day(period["since"]) or max(keys) > day(period["until"]):
                raise ValueError("Google date outside the requested test.")
        else:
            keys = [identifier(r["campaign_id"]) for r in rows]
            if params.get("campaign_ids") and set(keys) != set(params["campaign_ids"]):
                raise ValueError("Unexpected campaign in Google response.")
    else:
        if data["level"] != "ad":
            raise ValueError("Use Meta ad-level responses.")
        if sum((number(r, "spend") for r in rows), ZERO) != number(data, "total_spend"):
            raise ValueError("Meta spend does not reconcile.")
        keys = [identifier(r["ad_id"]) for r in rows]
        for row in rows:
            if (
                params.get("campaign_id")
                and row["campaign_id"] != params["campaign_id"]
            ):
                raise ValueError("Unexpected campaign in Meta response.")
            if (row["date_start"], row["date_stop"]) != (
                period["since"],
                period["until"],
            ):
                raise ValueError("Meta ad dates differ from the requested period.")
            kind = row["conversion_type"]
            if kind is None:
                if number(row, "conversions"):
                    raise ValueError("Meta reported conversions without a type.")
            elif kind not in META_EVENTS:
                raise ValueError(
                    "Unknown Meta event. Confirm the exact measurement basis."
                )
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate entity or date in response.")
    return data


def call_key(call):
    return json.dumps([call["tool"], call["arguments"]], sort_keys=True)


def reports(path, calls):
    text = (
        sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
    )
    receipts = json.loads(text, parse_float=Decimal)
    if not isinstance(receipts, list) or len(receipts) != len(calls):
        raise ValueError("Supply exactly one recorded result per requested read.")
    by_key = {call_key(item): item["response"] for item in receipts}
    if set(by_key) != {call_key(item) for item in calls}:
        raise ValueError(
            "Read arguments differ from the requested account, dates, filters or arms."
        )
    results = [check_response(item, by_key[call_key(item)]) for item in calls]
    if len({item["currency"] for item in results}) != 1:
        raise ValueError("Currency differs between reads.")
    return results


def meta_campaigns(results, event):
    # A zero-event ad still costs money. Exclude conflicting campaigns in both
    # periods as a unit, never just the expensive rows.
    excluded = set()
    for result in results:
        for row in result["rows"]:
            if row["conversion_type"] not in (None, event):
                excluded.add(identifier(row["campaign_id"]))
    return excluded


def share(row, field):
    return f"{number(row, field)}%" if row.get(field) is not None else ""


def entity_name(row, level):
    # The CSV importer treats certain prefixes as exported account totals.
    # MCP rows with an entity ID are real entities, even with those names.
    name = " ".join((row.get(level + "_name") or "").split())
    if not name or re.match(r"^(total:|总计[:：])", name, re.IGNORECASE):
        return row[level + "_id"]
    return name


def weekly_row(data, row, platform, event):
    base = {
        "Account ID": data["ad_account_id"],
        "Currency": data["currency"],
        "Campaign ID": identifier(row["campaign_id"]),
        "Campaign": entity_name(row, "campaign"),
        "Impressions": number(row, "impressions"),
        "Cost": number(row, "spend"),
    }
    if platform == "google":
        base["Clicks"] = number(row, "clicks")
        base["Search lost IS (budget)"] = share(row, "lost_to_budget_pct")
        base["Search lost IS (rank)"] = share(row, "lost_to_rank_pct")
        base["Campaign status"] = row.get("status", "")
        if event == "purchase":
            base["Purchases"] = number(row, "purchases")
            base["Purchase conversion value"] = number(row, "purchase_value")
        else:
            base["Conversions"] = number(row, "conversions")
    else:
        base["Ad set ID"] = identifier(row["adset_id"])
        base["Ad set name"] = entity_name(row, "adset")
        base["Ad ID"] = row["ad_id"]
        base["Ad name"] = entity_name(row, "ad")
        base["Link clicks"] = number(row, "link_clicks")
        base["Frequency"] = number(row, "frequency")
        base[event] = number(row, "conversions")
    return base
