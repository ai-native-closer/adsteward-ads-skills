"""Run recorded MCP responses through a copy of the single installed skill."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_portfolio import SOURCE, table, write

WINDOW = ["--as-of", "2026-06-05", "--lag", "7"]
GOOGLE = [
    "weekly",
    "google",
    "--account",
    "123-456-7890",
    "--event",
    "purchase",
    *WINDOW,
]
META = [
    "weekly",
    "meta",
    "--account",
    "act_9876543210",
    "--event",
    "omni_purchase",
    *WINDOW,
]
ARMS = [
    "experiment",
    "plan",
    "--control-id",
    "301",
    "--test-id",
    "309",
    "--as-of",
    "2026-06-30",
]


class ConnectedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scripts = self.root / "installed" / "scripts"
        shutil.copytree(
            SOURCE, self.scripts.parent, ignore=shutil.ignore_patterns("__pycache__")
        )

    def fixture(self, name):
        return json.loads(
            (self.scripts.parent / f"assets/connected/{name}.json").read_text()
        )

    def run_cli(
        self, *args, recording=None, output=None, fail=False, script="connected"
    ):
        flags = []
        if recording is not None:
            flags = ["--input", "-"]
        if output:
            flags.extend(["--out", output])
        result = subprocess.run(
            [sys.executable, self.scripts / f"{script}.py", *args, *flags],
            cwd=self.root,
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
            input=json.dumps(recording) if recording is not None else None,
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, 2 if fail else 0, result.stderr)
        return result.stderr if fail else result.stdout

    def test_generated_requests_match_recorded_calls(self):
        for args, platform in [(GOOGLE, "google"), (META, "meta")]:
            calls = json.loads(self.run_cli(*args))
            receipts = self.fixture(platform)
            for item in receipts:
                del item["response"]
            self.assertEqual(calls, receipts)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0]["arguments"]["until"], "2026-05-28")
        scoped = json.loads(self.run_cli(*META, "--campaign-id", "100"))
        self.assertEqual(
            [entry["arguments"]["campaign_id"] for entry in scoped], ["100", "100"]
        )

    def test_top_level_demo_purchase_basis(self):
        self.run_cli("weekly", "google", "--demo", output="google")
        report = (self.root / "google/weekly.md").read_text()
        for item in (
            "Synthetic sample",
            "65 `purchases`",
            "26.14 → 42.77",
            "15.31",
            "4 of 4 rows",
            "Lost IS to budget 5.0%",
        ):
            self.assertIn(item, report)
        self.assertIn("Hold.", report)
        self.run_cli("weekly", "google", "--demo", output="google", fail=True)
        self.assertEqual(report, (self.root / "google/weekly.md").read_text())

    def test_wrapper_reordering_and_provisional_data(self):
        rows = self.fixture("google")
        for item in rows:
            item["response"]["summary"] = "UNRELATED_RESPONSE_TEXT"
            item["response"] = {"structuredContent": item["response"], "isError": False}
        self.run_cli(*GOOGLE, recording=rows[::-1], output="review")
        report = (self.root / "review/weekly.md").read_text()
        self.assertIn("Hold changes", report)
        self.assertIn("65 `purchases`", report)
        for path in (self.root / "review").rglob("*"):
            if path.is_file():
                self.assertNotIn("UNRELATED_RESPONSE_TEXT", path.read_text())

    def test_primary_and_purchase_metrics_stay_separate(self):
        rows = self.fixture("google")
        for item in rows:
            item["arguments"]["conversion_basis"] = "primary"
            item["response"]["conversion_basis"] = "primary"
        self.run_cli(*GOOGLE, "--event", "primary", recording=rows, output="primary")
        report = (self.root / "primary/weekly.md").read_text()
        self.assertIn("75 `conversions`", report)
        self.assertNotIn("65 `purchases`", report)

    def test_named_entity_is_never_dropped_as_an_export_total(self):
        rows = self.fixture("google")
        rows[0]["response"]["rows"][0]["campaign_name"] = "Total: Brand"
        self.run_cli(*GOOGLE, recording=rows, output="total")
        report = (self.root / "total/weekly.md").read_text()
        self.assertIn("2,780.00 · 65", report)
        self.assertIn("4 of 4 rows", report)

    def test_meta_excludes_whole_campaign_in_both_periods(self):
        rows = self.fixture("meta")
        rows[1]["response"]["rows"][-1]["conversion_type"] = "omni_purchase"
        self.run_cli(*META, "--verified", recording=rows, output="report")
        report = (self.root / "report/weekly.md").read_text()
        for item in (
            "5 of 6 rows",
            "2,541.00 of 2,741.00",
            "2,264.00 of 2,364.00",
            "35.38 → 48.87",
            "Excluded campaign IDs · 110",
            "Test the opening",
            "1.0%",
        ):
            self.assertIn(item, report)
        self.assertNotIn("Workshop", report)

    def test_meta_keeps_zero_event_spend(self):
        rows = self.fixture("meta")
        row = rows[0]["response"]["rows"][0]
        row.update(conversion_type=None, conversions=0)
        self.run_cli(*META, recording=rows, output="zero")
        self.assertIn("2,541.00 · 38", (self.root / "zero/weekly.md").read_text())
        row["conversions"] = 1
        self.assertIn(
            "without a type",
            self.run_cli(*META, recording=rows, output="bad", fail=True),
        )

    def test_no_partial_or_mismatched_report(self):
        for override in (
            {"truncated": True},
            {"next_offset": 2},
            {"total_rows": 500},
            {"currency": "EUR"},
            {"result": "error"},
            {"ad_account_id": "1111111111"},
            {"dimension": "ad_group"},
            {"period": {"since": "2020-01-01"}},
            {"conversion_basis": "primary"},
            {"notes": ["All conversions are used."]},
        ):
            with self.subTest(override=override):
                rows = self.fixture("google")
                rows[0]["response"].update(override)
                self.run_cli(*GOOGLE, recording=rows, output="bad", fail=True)
                self.assertFalse((self.root / "bad").exists())

    def test_duplicate_ids_and_request_filters(self):
        rows = self.fixture("google")
        rows[0]["response"]["rows"][1]["campaign_id"] = "101"
        self.assertIn(
            "Duplicate", self.run_cli(*GOOGLE, recording=rows, output="bad", fail=True)
        )
        rows[0]["arguments"]["campaign_ids"] = ["101"]
        self.assertIn(
            "arguments", self.run_cli(*GOOGLE, recording=rows, output="bad", fail=True)
        )

    def test_totals_and_rounding(self):
        rows = self.fixture("google")
        rows[0]["response"]["totals"]["spend"] += 0.01
        self.run_cli(*GOOGLE, recording=rows, output="rounding")
        rows[0]["response"]["totals"]["spend"] += 100
        self.assertIn(
            "reconcile", self.run_cli(*GOOGLE, recording=rows, output="bad", fail=True)
        )
        meta = self.fixture("meta")
        meta[0]["response"]["total_spend"] += 1
        self.assertIn(
            "reconcile", self.run_cli(*META, recording=meta, output="bad", fail=True)
        )

    def prepare(self, platform):
        if platform == "meta":
            self.run_cli("weekly", "meta", "--demo", output="weekly")
        else:
            self.run_cli("google", "--demo", script="weekly", output="weekly")
        extra = (
            ["--control", "original", "--variant", "closeup"]
            if platform == "meta"
            else []
        )
        self.run_cli(
            "plan",
            "weekly",
            "--id",
            "follow",
            "--start",
            "2026-06-16",
            "--limit",
            "1300",
            "--min-gain",
            "4",
            *extra,
            script="experiment",
            output="plan",
        )

    def meta_days(self):
        self.prepare("meta")
        calls = json.loads(self.run_cli(*ARMS))
        receipts = self.fixture("meta-test")
        self.assertEqual(
            calls,
            [
                {"tool": item["tool"], "arguments": item["arguments"]}
                for item in receipts
            ],
        )
        return receipts

    def test_connected_plan_preserves_scope_and_confirmation(self):
        days = self.meta_days()
        self.assertEqual(len(days), 7)
        self.run_cli(*ARMS, "--account", "7777777777", fail=True)
        self.run_cli(*ARMS, "--event", "lead", fail=True)
        self.run_cli(*ARMS, "--test-id", "301", fail=True)
        self.run_cli(*ARMS, recording=days, output="missing")
        daily = table(self.root / "missing/daily.csv")
        self.assertEqual(daily[0]["Control creative"], "")
        self.assertEqual(daily[0]["Test events"], "4")
        self.assertIn("Incomplete", (self.root / "missing/readout.md").read_text())
        self.run_cli(*ARMS, "--settings-matched", recording=days, output="verify")
        self.assertIn("Verify", (self.root / "verify/readout.md").read_text())
        self.run_cli(
            *ARMS, "--settings-matched", "--verified", recording=days, output="settled"
        )
        self.assertIn("Keep", (self.root / "settled/readout.md").read_text())
        self.assertEqual(table(self.root / "plan/daily.csv")[0]["Test spend"], "")

    def test_actual_settings_and_missing_ads(self):
        days = self.meta_days()
        rows = table(self.root / "plan/daily.csv")
        for row in rows:
            row["Control creative"] = "original"
            row["Test creative"] = "closeup"
        rows[0]["Test creative"] = "original"
        write(self.root / "actual.csv", rows)
        self.run_cli(
            *ARMS,
            "--settings",
            "actual.csv",
            "--settings-matched",
            recording=days,
            output="bad",
            fail=True,
        )
        self.run_cli(*ARMS, "--settings", "actual.csv", recording=days, output="actual")
        self.assertIn("Off plan", (self.root / "actual/readout.md").read_text())
        partial = days[1]["response"]
        partial["rows"].pop()
        partial.update(total_rows=1, total_spend=120)
        self.run_cli(
            *ARMS, "--settings-matched", "--verified", recording=days, output="partial"
        )
        self.assertEqual(table(self.root / "partial/daily.csv")[1]["Test spend"], "")
        self.assertIn("Incomplete", (self.root / "partial/readout.md").read_text())
        days[0]["response"]["rows"][0]["conversion_type"] = "lead"
        self.assertIn(
            "outcome changed",
            self.run_cli(*ARMS, recording=days, output="bad", fail=True),
        )

    def test_google_date_reads_by_arm_and_lag(self):
        self.prepare("google")
        flags = [
            *ARMS,
            "--account",
            "1234567890",
            "--event",
            "purchase",
            "--control-id",
            "101",
            "--test-id",
            "109",
        ]
        calls = json.loads(self.run_cli(*flags))
        self.assertEqual(len(calls), 2)
        for item, spend, count in zip(calls, [70, 77], [3, 4]):
            values = {
                "spend": spend,
                "impressions": 1000,
                "clicks": 50,
                "purchases": count,
                "purchase_value": 400,
            }
            rows = [{"date": f"2026-06-{n}", **values} for n in range(16, 23)]
            totals = {key: value * 7 for key, value in values.items()}
            item["response"] = {
                "result": "ok",
                "ad_account_id": "1234567890",
                "platform": "google",
                "currency": "USD",
                "period": {"since": "2026-06-16", "until": "2026-06-22"},
                "dimension": "date",
                "conversion_basis": "purchase",
                "total_rows": 7,
                "rows": rows,
                "totals": totals,
            }
        flags.extend(["--verified", "--settings-matched"])
        self.run_cli(*flags, recording=calls[::-1], output="mature")
        self.assertIn("Keep", (self.root / "mature/readout.md").read_text())
        self.run_cli(*flags, "--as-of", "2026-06-29", recording=calls, output="early")
        self.assertIn("Wait", (self.root / "early/readout.md").read_text())
        calls[0]["arguments"]["campaign_ids"] = ["109"]
        self.run_cli(*flags, recording=calls, output="bad", fail=True)

    def test_store_plan_requires_store_data(self):
        self.run_cli("demo", script="experiment", output="plan")
        self.assertIn(
            "Store",
            self.run_cli(
                *ARMS, "--account", "1234567890", "--event", "purchase", fail=True
            ),
        )
