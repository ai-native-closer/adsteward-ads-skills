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

    def daily(self, platform, *args, **kwargs):
        return self.execute(
            platform,
            self.assets / (platform + "-daily/current.csv"),
            "--daily",
            "--end",
            "2026-05-28",
            "--currency",
            "USD",
            *args,
            **kwargs,
        )

    def history(self):
        with (self.out / "history.csv").open(encoding="utf-8-sig") as stream:
            return list(csv.DictReader(stream))

    def test_blended_target_can_hide_a_persistent_miss(self):
        report = self.execute("google", "--demo", "--daily")
        self.assertIn("Prior 8 weeks 30.00–42.00, median 36.00", report)
        self.assertIn("Change from last week 30.0%", report)
        self.assertIn("week ending 2026-06-04 on or after 2026-06-12", report)
        self.assertIn("7 of 8 prior weeks exceeded target", report)
        self.assertIn("315.00", report)
        self.assertFalse((self.out / "budget").exists())
        account = [row for row in self.history() if row["Level"] == "Account"]
        self.assertEqual(len(account), 9)
        self.assertEqual(float(account[0]["Spend"]), 1365)
        self.assertEqual(float(account[0]["Events"]), 35)
        generic = next(
            row for row in self.history() if row["Entity"] == "Generic [102]"
        )
        self.assertEqual(float(generic["Spend minus target × events"]), 315)
        self.assertEqual(
            generic["Source rows"],
            self.rows("campaigns")["Generic [102]"]["Current rows"],
        )

    def test_meta_history_changes_creative_decision_only_when_on_target(self):
        for limit, decision in (("40", "Watch CPA"), ("35", "Test a new hook")):
            report = self.daily("meta", *VERIFIED, "--cpa", limit, folder=limit)
            self.assertIn("Prior 8 weeks 30.00–45.00", report)
            self.assertEqual(
                self.rows("creatives")["Trail / Prospecting / Daybreak [301]"][
                    "Decision"
                ],
                decision,
            )
            self.assertIn(decision, (self.out / "creatives/report.html").read_text())
            self.assertEqual("Test the opening" in report, limit == "35")
        report = self.daily("meta", *VERIFIED[:-1], "--cpa", "35", folder="provisional")
        self.assertIn("Provisional comparison", report)
        self.assertNotIn("Test the opening", report)

    def test_older_gap_never_escalates_a_held_creative_test(self):
        path = self.assets / "meta-daily/current.csv"
        path.write_text(
            "\n".join(
                line
                for line in path.read_text().splitlines()
                if not line.startswith("2026-05-11")
            )
        )
        report = self.daily("meta", *VERIFIED, "--cpa", "40")
        self.assertIn("Hold the hook test", report)
        self.assertIn("Ad-set CPA meets target. Limited history.", report)
        self.assertIn("Check coverage on 2026-05-11", report)
        self.assertNotIn("Test the opening", report)
        self.assertIn(
            "Hook tests</dt><dd>0", (self.out / "creatives/report.html").read_text()
        )
        self.assertEqual(
            self.rows("creatives")["Trail / Prospecting / Daybreak [301]"]["Decision"],
            "Watch CPA",
        )

    def test_partial_older_week_cuts_history_without_cherry_picking(self):
        path = self.assets / "google-daily/current.csv"
        lines = path.read_text().splitlines()
        for gap, expected in (
            ("2026-04-08", "Prior 6 weeks"),
            ("2026-04-15", "Limited history"),
        ):
            path.write_text(
                "\n".join(line for line in lines if not line.startswith(gap))
            )
            report = self.daily("google", *VERIFIED, folder=gap)
            self.assertIn(expected, report)
            self.assertTrue(all(row["Start"] > gap for row in self.history()))
            self.assertNotIn("exceeded target", report)

    def test_low_volume_week_blocks_range_and_empty_week_has_no_cpa(self):
        path = self.assets / "google-daily/current.csv"
        lines = path.read_text().splitlines()
        for i, row in enumerate(lines[1:], 1):
            if row[:10] >= "2026-05-15":
                lines[i] = row.rsplit(",", 1)[0] + ",0"
        path.write_text("\n".join(lines))
        report = self.daily("google", *VERIFIED)
        self.assertIn("No events this week", report)
        self.assertNotIn("Within range", report)
        self.assertEqual(self.history()[0]["CPA"], "")

    def test_date_gaps_duplicate_grain_and_bad_scope(self):
        path = self.assets / "google-daily/current.csv"
        lines = path.read_text().splitlines()
        for data, expected in (
            (lines[:-2], "Missing daily coverage on 2026-05-28"),
            (lines + lines[-1:], "Repeated entity and date"),
            (
                [lines[0], lines[1].replace("example-google", "other"), *lines[2:]],
                "Mixed account",
            ),
            ([lines[0].replace("Day,", "Week,"), *lines[1:]], "Use Day"),
        ):
            path.write_text("\n".join(data))
            self.assertIn(expected, self.daily("google", fail=True))
            self.assertFalse(self.out.exists())

    def test_above_range_compares_only_to_prior_weeks(self):
        path = self.assets / "google-daily/current.csv"
        lines = path.read_text().splitlines()
        for index, line in enumerate(lines[1:], 1):
            if line[:10] >= "2026-05-22" and ",Generic," in line:
                fields = line.split(",")
                fields[4] = str(int(fields[4]) + 105)
                lines[index] = ",".join(fields)
        path.write_text("\n".join(lines))
        report = self.daily("google", *VERIFIED)
        self.assertIn(
            "Above range. Current CPA 60.00. Prior 8 weeks 30.00–42.00", report
        )
        self.assertIn("Review the highest-cost drivers", report)
        self.assertNotIn("exceeded target", report)

    def test_thin_prior_week_cannot_be_skipped_to_reach_six(self):
        path = self.assets / "meta-daily/current.csv"
        lines = path.read_text().splitlines()
        for index, line in enumerate(lines[1:], 1):
            if "2026-05-15" <= line[:10] <= "2026-05-21":
                lines[index] = line.rsplit(",", 1)[0] + ",0"
        path.write_text("\n".join(lines))
        report = self.daily("meta", *VERIFIED, "--cpa", "40")
        self.assertIn("Consecutive usable prior weeks: 0", report)
        self.assertIn("No bridge", report)
        self.assertNotIn("Test the opening", report)

    def test_earlier_and_lagged_rows_excluded_even_if_file_is_reversed(self):
        path = self.assets / "google-daily/current.csv"
        lines = path.read_text().splitlines()
        extras = [date + lines[-1][10:] for date in ("2026-03-26", "2026-05-30")]
        path.write_text("\n".join([lines[0], *extras, *reversed(lines[1:])]))
        report = self.daily("google", *VERIFIED)
        self.assertIn("Spend 1,365.00", report)
        self.assertIn(
            "2 rows outside", (self.out / "campaigns/report.html").read_text()
        )
        self.assertEqual(self.history()[-1]["Start"], "2026-03-27")

    def test_daily_options_and_platform_dates(self):
        self.assertIn(
            "Omit --previous",
            self.daily("google", "--previous", "other.csv", fail=True),
        )
        self.assertIn("seven-day", self.daily("google", "--days", "30", fail=True))
        path = self.assets / "meta-daily/current.csv"
        path.write_text(
            path.read_text().replace("2026-05-22,2026-05-22", "2026-05-22,2026-05-28")
        )
        self.assertIn("matching Reporting starts", self.daily("meta", fail=True))

    def test_one_skill_with_local_references(self):
        self.assertEqual(list(self.skill.rglob("SKILL.md")), [self.skill / "SKILL.md"])
        for path in self.skill.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if not link.startswith("https://"):
                    target = (path.parent / link).resolve()
                    self.assertTrue(
                        target.is_relative_to(self.skill) and target.is_file(), link
                    )

    def test_priorities_measure_exposure_and_reconcile_one_campaign(self):
        report = self.execute("google", "--demo")
        first, details = report.split("## Where CPA moved")
        self.assertIn("+180.00", first)
        ranked = re.findall(
            r"^\d+\. `([^`]+)` · ([\d,.]+) above target cost", first, re.MULTILINE
        )
        self.assertEqual(
            ranked, [("Generic [102]", "900.00"), ("Accessories [103]", "160.00")]
        )
        self.assertIn("150 clicks", first)
        rank_check = next(line for line in first.splitlines() if "Mid funnel" in line)
        self.assertIn("rank 31.0%, to budget 4.0%", rank_check)
        self.assertIn("ad relevance", rank_check)
        effects = re.search(
            r"click cost ([+\d.-]+), then outcomes per click ([+\d.-]+)\.", details
        )
        price, rate = map(float, effects.groups())
        self.assertAlmostEqual(price, (1620 / 900 - 1200 / 860) / (40 / 860), places=2)
        self.assertAlmostEqual(price + rate, 1620 / 18 - 1200 / 40)

    def test_provisional_report_withholds_priority_ranking(self):
        report = self.review(
            "google", "--as-of", "2026-06-04", "--verified", "--lag", "7", *LIMITS
        )
        first = report.split("## Where CPA moved")[0]
        self.assertIn("2026-06-05", first)
        self.assertNotIn("above target cost", first)
        self.assertFalse((self.out / "budget").exists())

    def test_demo_respects_the_requested_maturity_boundary(self):
        for date, ready in (
            ("2026-06-05", False),
            ("2026-06-11", False),
            ("2026-06-12", True),
        ):
            report = self.execute(
                "google", "--demo", "--lag", "14", "--as-of", date, folder=date
            )
            self.assertEqual((self.out / "budget").exists(), ready)
            self.assertEqual("7.00 of 35.00" in report, ready)
            if not ready:
                self.assertIn("2026-06-12", report)

    def test_meta_ranks_parent_spend_once_and_checks_shared_declines(self):
        report = self.execute("meta", "--demo")
        first = report.split("## Ad set drivers")[0]
        self.assertIn("+461.00", first)
        self.assertEqual(first.count("above target cost"), 3)
        self.assertIn("270.00 above target cost", first)
        self.assertIn("Several ads declined together", first)
        self.assertIn("Daybreak", first)
        self.assertNotIn("Sunrise", first)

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
                        checked = subprocess.run(
                            [
                                sys.executable,
                                script.with_name("read_summary.py"),
                                self.root / folder / "agent-summary.json",
                            ],
                            cwd=self.root,
                            capture_output=True,
                            text=True,
                            check=True,
                            timeout=10,
                        )
                        self.assertIn("6 / 94 / 94", checked.stdout)
                        self.assertIn("0.00 / 0.00 / 800.00", checked.stdout)
                        self.assertIn("conversions", checked.stdout)
                        self.assertIn(checked.stdout, result.stdout)
                for file in ("report.html", "review.csv"):
                    self.assertEqual(
                        (self.root / name / file).read_bytes(),
                        (self.root / module / file).read_bytes(),
                    )
