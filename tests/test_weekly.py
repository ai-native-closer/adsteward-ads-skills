"""Exercise a single installed copy of the paid media skill, including joined decisions."""

import csv
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
LIMITS = ("--roas", "4", "--headroom", "35", "--cpa", "40")
VERIFIED = ("--as-of", "2026-06-05", "--lag", "7", "--verified")


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.skill = self.root / "adsteward-ads"
        shutil.copytree(
            SKILLS / self.skill.name,
            self.skill,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        self.assets = self.skill / "assets"

    def execute(self, platform, *args, folder="report", fail=False):
        self.out = self.root / folder
        result = subprocess.run(
            [
                sys.executable,
                self.skill / "scripts/weekly.py",
                platform,
                *args,
                "--out",
                self.out,
            ],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if fail:
            self.assertEqual(result.returncode, 2, result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.out / "weekly.md").read_text()

    def review(self, platform, *args, **options):
        source = (
            self.assets
            if platform == "google"
            else self.assets / "meta-creative-fatigue"
        )
        return self.execute(
            platform,
            source / "current.csv",
            "--previous",
            source / "previous.csv",
            "--end",
            "2026-05-28",
            "--currency",
            "USD",
            *args,
            **options,
        )

    def rows(self, name):
        with (self.out / name / "review.csv").open(encoding="utf-8-sig") as f:
            return {r["Entity"]: r for r in csv.DictReader(f)}

    def test_one_skill_with_local_references(self):
        self.assertEqual(list(self.skill.rglob("SKILL.md")), [self.skill / "SKILL.md"])
        for path in self.skill.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if not link.startswith("https://"):
                    target = (path.parent / link).resolve()
                    self.assertTrue(
                        target.is_relative_to(self.skill) and target.is_file(), link
                    )

    def test_weekly_budget_filters_rank_conflict_before_allocating(self):
        report = self.execute("google", "--demo")
        self.assertIn("CPA 26.14 → 42.77 (+16.63)", report)
        self.assertIn("+15.31 to blended CPA", report)
        self.assertIn("7.00 of 35.00. Unused 28.00", report)
        self.assertIn("0/150 clicks", report)
        self.assertEqual(
            self.rows("campaigns")["Mid funnel [104]"]["Decision"], "Rank pressure"
        )
        budget = self.rows("budget")
        self.assertEqual(budget["Mid funnel [104]"]["Decision"], "Review first")
        self.assertEqual(float(budget["Brand [101]"]["Extra per day"]), 7)
        self.assertAlmostEqual(
            sum(float(row["Extra per day"]) for row in budget.values()), 7
        )
        # Make the rank-constrained campaign the strongest ROAS candidate.
        for path in self.assets.glob("*.csv"):
            path.write_text(
                path.read_text().replace(",3150,", ",9000,").replace(",3300,", ",8500,")
            )
        limited = self.execute("google", "--demo", "--headroom", "5", folder="limited")
        self.assertIn("Daily 70.00 → 75.00", limited)
        self.assertIn("5.00 of 5.00", limited)

    def test_tracking_and_lag_gate_both_levels(self):
        for folder, args in (
            ("early", ("--as-of", "2026-06-04", "--lag", "7", "--verified")),
            ("unverified", VERIFIED[:-1]),
        ):
            report = self.review("google", *args, *LIMITS, folder=folder)
            self.assertIn("Hold changes", report)
            self.assertFalse((self.out / "budget").exists())
            self.assertIn("campaigns/report.html", report)
        meta = self.review("meta", *VERIFIED[:-1], folder="meta")
        self.assertNotIn("Test the opening", meta)
        self.assertEqual(
            {row["Decision"] for row in self.rows("creatives").values()}, {"Hold"}
        )

    def test_optional_budget_inputs(self):
        text = self.review("google", *VERIFIED)
        self.assertIn("ROAS floor", text)
        self.assertFalse((self.out / "budget").exists())
        for path in self.assets.glob("*.csv"):
            path.write_text(path.read_text().replace(",3360,", ",,"))
        missing = self.review("google", *VERIFIED, *LIMITS, folder="missing")
        self.assertIn("Reconcile purchase value", missing)
        self.assertFalse((self.out / "budget").exists())
        for path in self.assets.glob("*.csv"):
            path.write_text(path.read_text().replace(",Purchases,", ",Conversions,"))
        generic = self.review("google", *VERIFIED, *LIMITS, folder="generic")
        self.assertIn("explicit Purchases", generic)
        self.assertFalse((self.out / "budget").exists())

    def test_changed_campaign_list(self):
        path = self.assets / "current.csv"
        path.write_text("\n".join(path.read_text().splitlines()[:-1]))
        report = self.review("google", *VERIFIED, *LIMITS)
        self.assertIn("1 absent", report)
        self.assertEqual(
            self.rows("campaigns")["Mid funnel [104]"]["Decision"], "Missing now"
        )
        self.assertFalse((self.out / "budget").exists())

    def test_meta_uses_one_population_for_two_levels(self):
        report = self.execute("meta", "--demo")
        self.assertIn("Spend 2,541.00 · 52", report)
        self.assertIn("Link CTR +15.73", report)
        self.assertIn(
            "Test the opening of `Trail / Prospecting / Daybreak [301]`", report
        )
        self.assertIn("Hold individual refreshes", report)
        self.assertIn("Weak baseline", report)
        self.assertNotIn("Modeled extra", report)
        for level in ("ad-sets", "creatives"):
            rows = self.rows(level).values()
            self.assertEqual(sum(float(row["Spend"]) for row in rows), 2541)
            self.assertEqual(sum(float(row["Events"]) for row in rows), 52)
        self.assertNotIn("Frequency", self.rows("ad-sets")["Trail / Warm"])

    def test_new_or_missing_peer_blocks_test_in_summary_and_detail(self):
        for period in ("previous", "current"):
            path = self.assets / "meta-creative-fatigue" / (period + ".csv")
            path.write_text(
                "\n".join(
                    line
                    for line in path.read_text().splitlines()
                    if "Field notes" not in line
                )
            )
            report = self.review("meta", *VERIFIED, folder=period)
            self.assertIn("Hold the hook test", report)
            self.assertNotIn("Test the opening", report)
            self.assertEqual(
                self.rows("creatives")["Trail / Prospecting / Daybreak [301]"][
                    "Decision"
                ],
                "Verify peers",
            )
            html = (self.out / "creatives/report.html").read_text()
            self.assertIn("Hook tests</dt><dd>0", html)
            self.assertNotIn("Test a new hook", html)

    def test_wrong_account_platform_and_grain_stop_before_writing(self):
        current = self.assets / "current.csv"
        previous = self.assets / "previous.csv"
        originals = [p.read_text().splitlines() for p in (current, previous)]
        for column, values, error in (
            ("Account ID", ("A", "B"), "Mixed account"),
            ("Ad platform", ("Meta", "Meta"), "Verify the platform"),
            ("Ad group", ("group", "group"), "campaign-level"),
        ):
            for path, lines, value in zip((current, previous), originals, values):
                path.write_text(
                    "\n".join(
                        [column + "," + lines[0]]
                        + [value + "," + line for line in lines[1:]]
                    )
                )
            self.assertIn(error, self.review("google", fail=True))
            self.assertFalse(self.out.exists())

    def test_prior_output_protected(self):
        report = self.execute("google", "--demo")
        self.assertIn("new --out", self.execute("meta", "--demo", fail=True))
        self.assertEqual((self.out / "weekly.md").read_text(), report)
        self.assertFalse((self.out / "creatives").exists())

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Excel is optional")
    def test_excel_evidence_agrees_with_held_test(self):
        from openpyxl import load_workbook

        path = self.assets / "meta-creative-fatigue/previous.csv"
        path.write_text(path.read_text().replace(",302,", ",998,"))
        self.review("meta", *VERIFIED, "--xlsx")
        for level in ("ad-sets", "creatives"):
            book = load_workbook(self.out / level / "review.xlsx", read_only=True)
            try:
                data = list(book.active.values)
                self.assertEqual(
                    [r[1] for r in data[1:]],
                    [r["Decision"] for r in self.rows(level).values()],
                )
            finally:
                book.close()
        self.assertIn(
            "Verify peers", [r["Decision"] for r in self.rows("creatives").values()]
        )

    def test_specialist_demos_work_from_one_install(self):
        pairs = {
            "google-ads-audit": "google_campaigns",
            "negative-keyword-guard": "search_terms",
            "pmax-product-audit": "products",
            "meta-ads-audit": "meta_funnel",
            "meta-creative-fatigue": "creative_fatigue",
            "ads-scaling-advisor": "scaling",
        }
        for name, module in pairs.items():
            with self.subTest(name=name):
                standalone = SKILLS / name / "scripts/review.py"
                bundled = self.skill / "scripts" / (module + ".py")
                for script, folder in ((standalone, name), (bundled, module)):
                    args = ["--agent-summary"] if module == "search_terms" else []
                    result = subprocess.run(
                        [sys.executable, script, "--demo", *args, "--out", folder],
                        cwd=self.root,
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=20,
                    )
                    if args:
                        self.assertIn("6 / 94 / 94", result.stdout)
                        self.assertNotIn("tent", result.stdout + result.stderr)
                for file in ("report.html", "review.csv"):
                    self.assertEqual(
                        (self.root / name / file).read_bytes(),
                        (self.root / module / file).read_bytes(),
                    )
