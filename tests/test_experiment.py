"""Exercise the plan and follow-up through a standalone skill installation."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from test_portfolio import SOURCE, table, write


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skill = self.root / "installed"
        shutil.copytree(
            SOURCE, self.skill, ignore=shutil.ignore_patterns("__pycache__")
        )
        self.example = table(self.skill / "assets/experiment/current.csv")
        self.plan = self.root / "plan"

    def cli(self, *args, out="plan", script="experiment", fail=False):
        result = subprocess.run(
            [sys.executable, self.skill / f"scripts/{script}.py", *args, "--out", out],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, 2 if fail else 0, result.stderr)
        return result.stderr if fail else result.stdout

    def prepare(self, *args, fail=False):
        return self.cli(
            "plan",
            "source",
            "--id",
            "channel-shift",
            "--start",
            "2026-06-16",
            "--limit",
            "1300",
            "--min-gain",
            "5",
            *args,
            fail=fail,
        )

    def review(
        self, decision, rows=None, *, date="2026-07-07", verified=True, out="check"
    ):
        args = ["review", "plan", "--as-of", date]
        if rows is not None:
            write(self.root / "snapshot.csv", rows)
            args.extend(["--daily", "snapshot.csv"])
        if verified:
            args.append("--verified")
        self.cli(*args, out=out)
        self.report = (self.root / out / "readout.md").read_text()
        (self.row,) = table(self.root / out / "decision.csv")
        self.assertEqual(self.row["Decision"], decision, self.report)
        self.assertIn(f"· {decision}\n", self.report)

    def test_demo_and_first_valid_read_date(self):
        self.cli("demo")
        result = (self.plan / "readout.md").read_text()
        self.assertIn("Synthetic example", result)
        self.assertIn("56.00 without 2026-06-21", result)
        self.assertIn("contribution after ads 290.00", result)
        self.assertIn("contribution after ads 360.00", result)
        self.review("Keep")
        self.assertEqual(result, self.report)
        self.assertEqual(Decimal(self.row["Gain"]), 70)
        self.assertEqual(self.row["Read date"], "2026-07-07")
        self.assertEqual(self.row["Applied days"], "7")

    def test_no_early_result_or_unverified_winner(self):
        self.cli("demo")
        for date, state, spend in (
            ("2026-06-16", "Not started", 0),
            ("2026-06-17", "Running", 178),
            ("2026-06-23", "Wait", 1260),
            ("2026-07-06", "Wait", 1260),
            ("2026-07-07", "Verify", 1260),
        ):
            self.review(state, date=date, verified=state != "Verify", out=date)
            self.assertEqual(Decimal(self.row["Test spend"]), spend)
            self.assertEqual(self.row["Gain"], "")
            self.assertNotIn("Observed gain", self.report)

    def test_blank_plan_to_filled_snapshot(self):
        self.cli("--demo", script="portfolio", out="source")
        self.prepare("--lag", "14", "--min-gain", "35")
        rows = table(self.plan / "daily.csv")
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]["Test Google"], "")
        self.review("Unconfirmed", out="empty")
        self.assertEqual(self.row["Test spend"], "")
        self.assertIn("0 of 7 completed days", self.report)
        self.review("Keep", self.example)
        self.assertEqual(rows, table(self.plan / "daily.csv"))
        self.assertIn("fresh", self.cli("demo", fail=True))
        self.assertEqual(rows, table(self.plan / "daily.csv"))

    def test_actual_settings_distinct_from_missing_outcomes(self):
        self.cli("demo")
        rows = self.example
        rows[0]["Test events"] = ""
        self.review("Incomplete", rows, out="gap")
        self.assertIn("2026-06-16", self.row["Reason"])
        self.assertEqual(self.row["Applied days"], "7")
        for row in rows:
            row["Test Google"], row["Test Meta"] = "100.00", "80"
            row["Test events"] = ""
        self.review("Not implemented", rows)
        self.assertEqual(self.row["Applied days"], "0")
        self.review("Incomplete", rows[1:], out="missing")

    def test_partial_week_and_control_drift(self):
        self.cli("demo")
        rows = self.example
        rows[2]["Test Google"], rows[2]["Test Meta"] = "100", "80"
        self.review("Off plan", rows)
        self.assertEqual(self.row["Applied days"], "6")
        self.assertIn("2026-06-18", self.row["Reason"])
        rows[2]["Test Google"], rows[2]["Test Meta"] = "92", "88"
        rows[3]["Control Google"] = "99"
        self.review("Off plan", rows, out="drift")
        self.assertEqual(self.row["Gain"], "")

    def test_limit_has_priority_even_with_missing_metrics(self):
        self.cli("demo")
        rows = self.example
        rows[0]["Control events"] = ""
        rows[0]["Test spend"] = "1300"
        self.review("Stop", rows, date="2026-06-17", verified=False)
        self.review("Stop", rows, out="late")
        self.assertEqual(self.row["Gain"], "")

    def test_early_spend_limit_still_stops_after_refunds_settle(self):
        self.cli("demo")
        rows = self.example
        for row, spend in zip(rows, [217, 217, 217, 217, 216, 216, 0]):
            row["Test spend"] = str(spend)
            row["Test pre-ad contribution"] = "300" if spend else "0"
            row["Test events"] = "7" if spend else "0"
        self.review("Stop", rows, date="2026-06-22", out="early")
        self.review("Stop", list(reversed(rows)))
        self.assertIn("2026-06-21", self.row["Reason"])
        rows[5]["Test spend"] = "116"
        rows[6]["Test spend"] = "100"
        self.review("Keep", rows, out="exact-on-last-day")

    def test_mixed_logs_and_invalid_dates_rejected(self):
        self.cli("demo")
        for field, value in (
            ("Experiment", "another"),
            ("Currency", "GBP"),
            ("Test spend", "-1"),
            ("Date", "2026-06-17"),
            ("Date", "2026-06-15"),
            ("Test events", "2.3"),
        ):
            rows = list(self.example)
            rows[0] = {**rows[0], field: value}
            write(self.plan / "daily.csv", rows)
            self.cli("review", "plan", "--as-of", "2026-07-07", out="bad", fail=True)
            self.assertFalse((self.root / "bad").exists())

    def test_rollback_when_refunds_erase_the_gain(self):
        self.cli("demo")
        rows = self.example
        rows[0]["Test pre-ad contribution"] = "148"
        self.review("Roll back", rows)
        self.assertEqual(Decimal(self.row["Gain"]), 0)
        self.assertIn("Restore Google 100, Meta 80", self.report)
        rows[0]["Test pre-ad contribution"] = "-5"
        self.review("Roll back", rows, out="negative")
        self.assertEqual(Decimal(self.row["Gain"]), -153)

    def test_concentrated_gain_and_small_sample(self):
        self.cli("demo")
        rows = self.example
        for row in rows:
            row["Test pre-ad contribution"] = row["Control pre-ad contribution"]
        rows[-1]["Test pre-ad contribution"] = "304"
        self.review("Inconclusive", rows)
        self.assertEqual(Decimal(self.row["Gain"]), 70)
        self.assertIn("2026-06-22", self.row["Reason"])
        rows[-1]["Test pre-ad contribution"] = "250"
        self.review("Inconclusive", rows, out="small")
        self.assertIn("short", self.row["Reason"])
        for row in rows:
            row["Test events"] = "0"
        self.review("Inconclusive", rows, out="thin")
        self.assertEqual(self.row["Gain"], "")

    def test_mixed_portfolio_reports_rejected(self):
        self.cli("--demo", script="portfolio", out="source")
        path = self.root / "source/profit.csv"
        rows = table(path)
        rows[0]["Currency"] = "CAD"
        write(path, rows)
        self.assertIn("currencies", self.prepare(fail=True))
        self.assertFalse(self.plan.exists())

    def test_growth_counts_extra_spend(self):
        self.cli("--demo", "--extra", "20", script="portfolio", out="source")
        self.prepare()
        rows = self.example
        for row in rows:
            row["Test Google"] = "100"
            row["Test spend"] = str(int(row["Test spend"]) + 5)
        self.review("Keep", rows)
        self.assertEqual(Decimal(self.row["Gain"]), 35)

    def test_source_window_and_thresholds_cannot_be_weakened(self):
        self.cli("google", "--demo", script="weekly", out="source")
        for flag, value in (
            ("--lag", "6"),
            ("--days", "5"),
            ("--cpa", "41"),
            ("--roas", "3.99"),
            ("--start", "2026-06-04"),
            ("--pick", "2"),
        ):
            self.prepare(flag, value, fail=True)
            self.assertFalse(self.plan.exists())
        self.prepare("--roas", "4.125", "--cpa", "30", "--days", "8", "--lag", "8")
        data = json.loads((self.plan / "plan.json").read_text())
        self.assertEqual(
            [data[k] for k in ("roas", "cpa", "days", "lag")], ["4.125", "30", 8, 8]
        )

    def test_google_purchase_gain_and_roas_guardrail(self):
        self.cli("google", "--demo", script="weekly", out="source")
        self.prepare()
        rows = table(self.plan / "daily.csv")
        for row in rows:
            row.update(
                {
                    "Control budget": "70",
                    "Test budget": "77",
                    "Control spend": "70",
                    "Test spend": "77",
                    "Control events": "3",
                    "Test events": "4",
                    "Control purchase value": "350",
                    "Test purchase value": "308",
                }
            )
        self.review("Keep", rows)
        self.assertIn("Brand [101]", self.report)
        self.assertIn("ceiling 40.00", self.report)
        self.assertEqual(Decimal(self.row["Gain"]), 7)
        rows[0]["Test events"] = "3.312345"
        self.review("Keep", rows, out="fractional")
        self.assertEqual(Decimal(self.row["Gain"]), Decimal("6.312345"))
        rows[0]["Test purchase value"] = "307.99"
        self.review("Roll back", rows, out="floor")
        self.assertIn("ROAS", self.row["Reason"])
        rows[0]["Test purchase value"] = "350"
        rows[1]["Test purchase value"] = "300"
        self.review("Inconclusive", rows, out="fragile")
        self.assertIn("ROAS", self.row["Reason"])

    def test_meta_weighted_cpa_and_target(self):
        self.cli(
            "meta", "--demo", "--daily", "--cpa", "35", script="weekly", out="source"
        )
        self.prepare(fail=True)
        self.prepare("--control", "original", "--variant", "closeup")
        rows = table(self.plan / "daily.csv")
        for row in rows:
            row.update(
                {
                    "Control creative": "original",
                    "Test creative": "closeup",
                    "Control spend": "120",
                    "Test spend": "120",
                    "Control events": "3",
                    "Test events": "4",
                }
            )
        rows[0]["Test events"] = "3"
        self.review("Keep", rows)
        self.assertIn("Daybreak", self.report)
        self.assertIn("ceiling 35.00", self.report)
        self.assertIn("CPA 31.11", self.report)
        self.assertEqual(Decimal(self.row["Gain"]), Decimal("8.888889"))
        for row in rows:
            row["Test events"] = "3"
            row["Control events"] = "2"
        self.review("Roll back", rows, out="ceiling")
        self.assertIn("cost per event", self.row["Reason"])

    def test_watch_cpa_is_not_a_creative_test(self):
        self.cli("meta", "--demo", "--daily", script="weekly", out="source")
        error = self.prepare("--control", "original", "--variant", "closeup", fail=True)
        self.assertIn("no eligible test", error)

    def test_malformed_plan_does_not_create_a_review(self):
        self.cli("demo")
        path = self.plan / "plan.json"
        data = json.loads(path.read_text())
        for field, value in (
            ("days", 1),
            ("start", None),
            ("original", "ab"),
            ("lag", 0.5),
            ("kind", "other"),
        ):
            path.write_text(json.dumps({**data, field: value}))
            self.cli("review", "plan", "--as-of", "2026-07-07", out="bad", fail=True)
            self.assertFalse((self.root / "bad").exists())
