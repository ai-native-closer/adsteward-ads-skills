"""Verify store economics, allocation and coverage through the installed CLI."""

import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "skills/adsteward-ads"
VERIFIED = ["--verified", "--as-of", "2026-06-15", "--lag", "14"]


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skill = self.root / "installed"
        shutil.copytree(
            SOURCE, self.skill, ignore=shutil.ignore_patterns("__pycache__")
        )
        examples = self.skill / "assets/portfolio"
        self.orders = table(examples / "orders.csv")
        self.spend = table(examples / "spend.csv")

    def run_report(self, *options, demo=False, folder="result", fail=False):
        self.out = self.root / folder
        if demo:
            source = ["--demo"]
        else:
            write(self.root / "spend.csv", self.spend)
            write(self.root / "orders.csv", self.orders)
            source = ["spend.csv", "--orders", "orders.csv"]
        result = subprocess.run(
            [
                sys.executable,
                self.skill / "scripts/portfolio.py",
                *source,
                *options,
                "--out",
                self.out,
            ],
            cwd=self.root,
            text=True,
            check=False,
            capture_output=True,
            timeout=20,
        )
        self.assertNotIn("sample-1-", result.stderr + result.stdout)
        if fail:
            self.assertEqual(result.returncode, 2, result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("portfolio.md", "profit.csv", "budget.csv"):
            self.assertNotIn("sample-1-", (self.out / name).read_text())
        self.profit = {}
        for row in table(self.out / "profit.csv"):
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
            self.profit[row["Scope"]] = row
        self.budget = {x["Channel"]: x for x in table(self.out / "budget.csv")}
        return (self.out / "portfolio.md").read_text()

    def changes(self):
        return [Decimal(self.budget[name]["Change"]) for name in ("Google", "Meta")]

    def test_account_profit_and_transfer(self):
        result = self.run_report(demo=True)
        self.assertIn("Reallocate 8.00/day", result)
        self.assertIn("Unused 12.00", result)
        self.assertIn("180.00 → 180.00", result)
        self.assertEqual(self.changes(), [-8, 8])
        google, meta, total = (
            self.profit[name] for name in ("Google", "Meta", "Combined")
        )
        self.assertGreater(
            Decimal(google["Platform ROAS"]), Decimal(meta["Platform ROAS"])
        )
        self.assertAlmostEqual(
            float(google["Break-even net ROAS"]), 2600 / 550, places=5
        )
        self.assertEqual(
            [
                total[x]
                for x in ("Unique orders", "Orders claimed by both", "Net sales")
            ],
            ["40", "2", "4500"],
        )
        self.assertEqual(
            [x["Contribution after ads"] for x in (google, meta, total)],
            ["-150", "440", "290"],
        )
        self.assertEqual(
            google["High after ads across known overlap assignments"], "-40"
        )
        self.assertEqual(meta["Low after ads across known overlap assignments"], "330")
        self.assertEqual(total["Platform ROAS"], "")

    def test_extra_and_partial_cent_cap(self):
        report = self.run_report(*VERIFIED, "--extra", "20")
        self.assertEqual(self.changes(), [0, 8])
        self.assertIn("180.00 → 188.00", report)
        self.assertIn("56.00", report)
        self.spend[-1]["Max daily"] = "82.75"
        self.run_report(*VERIFIED, "--shift", "5.03", folder="bounded")
        self.assertEqual(self.changes(), [Decimal("-2.75"), Decimal("2.75")])
        self.spend[-2]["Min daily"] = "99.98"
        self.run_report(*VERIFIED, "--shift", "5.03", folder="protected")
        self.assertEqual(self.changes(), [Decimal("-0.02"), Decimal("0.02")])

    def test_overlap_can_reverse_transfer_without_erasing_extra_case(self):
        for count in (2, 4):
            for index in (count + 1, count + 2):
                row = next(
                    r
                    for r in self.orders
                    if r["Order key"] == f"sample-1-M-{index:02d}"
                )
                self.orders.append(dict(row, Claim="Google"))
            self.spend[-2]["Reported revenue"] = str(3200 + 100 * count)
            for mode in ("--shift", "--extra"):
                self.run_report(*VERIFIED, mode, "20", folder=f"{count}{mode}")
                self.assertEqual(
                    self.profit["Combined"]["Contribution after ads"], "290"
                )
                expected = 8 if mode == "--extra" and count == 2 else 0
                self.assertEqual(self.changes(), [0, expected])

    def test_profitable_channels_keep_base_and_share_one_extra_limit(self):
        for row in self.orders:
            if row["Owner"] == "Google":
                row["COGS"] = "20"
        self.run_report(*VERIFIED, "--shift", "20")
        self.assertEqual(self.changes(), [0, 0])
        self.run_report(*VERIFIED, "--extra", "13.25", folder="growth")
        self.assertEqual(self.changes(), [10, Decimal("3.25")])

    def test_budget_change_and_underpacing_limit_transfers(self):
        self.spend[-1]["Daily budget"] = "90"
        report = self.run_report(*VERIFIED, "--shift", "20")
        self.assertIn("stable daily budget", report)
        self.assertEqual(self.changes(), [0, 0])
        self.spend[1]["Daily budget"] = "90"
        report = self.run_report(*VERIFIED, "--shift", "20", folder="delivery")
        self.assertIn("below 90%", report)
        self.assertEqual(self.changes(), [0, 0])

    def test_duplicate_claims_and_conflicting_owner(self):
        self.orders.extend(self.orders[-3:])
        self.run_report(*VERIFIED, "--shift", "20")
        self.assertEqual(self.profit["Combined"]["Unique orders"], "40")
        self.assertEqual(self.changes(), [-8, 8])
        self.orders.append(dict(self.orders[-1], Owner="Google"))
        result = self.run_report(*VERIFIED, "--shift", "20", folder="conflict")
        self.assertIn("Channel contribution withheld", result)
        self.assertEqual(self.profit["Google"]["Contribution after ads"], "")
        self.assertEqual(self.profit["Combined"]["Contribution after ads"], "290")
        self.assertEqual(self.changes(), [0, 0])

    def test_incomplete_prior_claims_block_test(self):
        for row in self.orders:
            if row["Date"] < "2026-05-22":
                row["Claim"] = ""
        result = self.run_report(*VERIFIED, "--shift", "20")
        self.assertIn("0 of 40 orders", result)
        self.assertIn("incomplete claim coverage", result)
        self.assertEqual(self.changes(), [0, 0])

    def test_store_only_reports_credit_limit_and_missing_owners(self):
        for row in self.orders:
            del row["Claim"]
        result = self.run_report(*VERIFIED, "--shift", "20")
        self.assertIn("Platform overlap is unknown", result)
        self.assertEqual(self.profit["Combined"]["Orders claimed by both"], "")
        self.orders[-1]["Owner"] = ""
        result = self.run_report(*VERIFIED, "--extra", "20", folder="missing")
        self.assertEqual(self.changes(), [0, 0])
        self.assertIn("Channel contribution withheld", result)

    def test_conflicting_order_and_bad_money_fail_privately(self):
        for field, value in (
            ("Sales", "111"),
            ("Other costs", "sample-1-private"),
            ("Refunds", "500"),
            ("Date", "2026-05-16"),
            ("Currency", "EUR"),
            ("Store", "elsewhere"),
            ("COGS", ""),
        ):
            self.orders.append({**self.orders[-1], field: value})
            with self.subTest(field=field):
                message = self.run_report(fail=True)
                self.assertIn("Orders row", message)
                self.assertFalse(self.out.exists())
            self.orders.pop()

    def test_unverified_lag_and_prior_period_required(self):
        for index, flags in enumerate(
            ([], ["--verified", "--as-of", "2026-06-11", "--lag", "14"])
        ):
            result = self.run_report(*flags, "--shift", "20", folder=str(index))
            self.assertIn("Provisional", result)
            self.assertEqual(self.changes(), [0, 0])
        self.spend = self.spend[-2:]
        self.orders = [row for row in self.orders if row["Date"] >= "2026-05-22"]
        result = self.run_report(*VERIFIED, "--extra", "20")
        self.assertIn("preceding period", result)
        self.assertEqual(self.changes(), [0, 0])

    def test_period_scope_and_repeated_spend(self):
        self.spend.append(self.spend[-1])
        self.assertIn("one spend row", self.run_report(fail=True))
        self.spend.pop()
        self.spend[-1]["Start"] = "2026-05-21"
        self.assertIn("same periods", self.run_report(fail=True))
        self.spend[-2]["Start"] = "2026-05-21"
        self.assertIn("overlap", self.run_report(fail=True))
        self.assertFalse(self.out.exists())

    def test_negative_order_contribution_and_zero_spend(self):
        loss = dict(self.orders[-1], Refunds="110")
        self.orders[-1] = loss
        self.orders.append(dict(loss, Claim="Google"))
        self.run_report(*VERIFIED, "--shift", "20")
        self.assertEqual(
            self.profit["Google"]["Low after ads across known overlap assignments"],
            "-200",
        )
        self.spend[-1]["Spend"] = "0"
        self.run_report(*VERIFIED, "--extra", "20", folder="zero")
        self.assertEqual(self.changes(), [0, 0])
        self.assertEqual(self.profit["Meta"]["Platform ROAS"], "")

    def test_repeat_cannot_replace_report_and_modes_are_exclusive(self):
        initial = self.run_report(demo=True)
        self.assertIn(
            "new --out", self.run_report("--extra", "10", demo=True, fail=True)
        )
        self.assertEqual((self.out / "portfolio.md").read_text(), initial)
        self.run_report(
            "--shift", "20", "--extra", "1", demo=True, folder="bad", fail=True
        )
        self.assertFalse(self.out.exists())
