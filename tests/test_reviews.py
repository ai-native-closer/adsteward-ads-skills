"""Exercise installed skill entry points in an unrelated directory using real exports of synthetic data."""

import csv
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills"
GOOGLE = "google-ads-audit"
META = "meta-ads-audit"
NEG = "negative-keyword-guard"
PMA = "pmax-product-audit"
SCALE = "ads-scaling-advisor"
FATIGUE = "meta-creative-fatigue"


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base / "result"

    def execute(self, name, *args, fail=False):
        cmd = [
            sys.executable,
            str(ROOT / name / "scripts" / "review.py"),
            *args,
            "--out",
            self.out,
        ]
        result = subprocess.run(
            cmd,
            check=False,
            cwd=self.base,
            capture_output=True,
            text=True,
            timeout=20,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        self.console = result.stdout + result.stderr
        if fail:
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse(self.out.exists())
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.out / "review.csv").open(encoding="utf-8-sig") as f:
            return {row["Entity"]: row for row in csv.DictReader(f)}

    def sample(self, name, extra=()):
        return self.execute(name, "--demo", *extra)

    def real(self, name, current, previous=None, extra=(), fail=False):
        path = self.base / "export.csv"
        path.write_bytes(current if isinstance(current, bytes) else current.encode())
        compare = []
        if previous:
            prev = self.base / "previous.csv"
            prev.write_text(previous)
            compare = ["--history" if name == NEG else "--previous", prev]
        return self.execute(
            name,
            path,
            *compare,
            "--end",
            "2026-05-28",
            "--currency",
            "USD",
            *extra,
            fail=fail,
        )

    def test_account_bridge_and_total(self):
        rows = self.sample(GOOGLE)
        self.assertEqual(len(rows), 4)
        self.assertAlmostEqual(
            sum(float(x["CPA contribution"]) for x in rows.values()),
            2780 / 65 - 2300 / 88,
            places=5,
        )
        self.assertEqual(rows["Brand [101]"]["Decision"], "Budget pressure")
        self.assertEqual(rows["Mid funnel [104]"]["Decision"], "Rank pressure")

    def test_change_from_exit(self):
        data = "Campaign,Cost,Impressions,Clicks,Conversions\nA,1000,900,400,10\nB,500,710,210,10\n"
        result = self.real(
            GOOGLE, data + "C,50,150,40,2\n", data + "D,100,560,250,100\n"
        )
        self.assertEqual(float(result["A"]["CPA contribution"]), 0)
        self.assertEqual(result["D"]["Events"], "")
        self.assertEqual(float(result["D"]["Prior events"]), 100)
        self.assertAlmostEqual(
            sum(float(x["CPA contribution"]) for x in result.values()),
            1550 / 22 - 1600 / 120,
            places=5,
        )

    def test_recent_conflict_missing_in_history(self):
        data = "Campaign,Ad group,Search term,Cost,Conversions\nC,A,hat,60,0\n"
        rows = self.real(NEG, data + "C,A,wool hat,80,6\n", data)
        self.assertEqual(rows["C / A / hat"]["Decision"], "Coverage gap")
        self.assertIn("wool hat", rows["C / A / hat"]["Evidence"])
        self.assertEqual(rows["C / A / hat"]["Phrase events"], "")

    def test_meta_decomposition(self):
        data = self.sample(META)
        for row in data.values():
            self.assertAlmostEqual(
                sum(
                    float(row[k + " effect"])
                    for k in ["CPM", "Link CTR", "Events/click"]
                ),
                float(row["CPA"]) - float(row["Prior CPA"]),
                places=5,
            )
        self.assertEqual(data["Spring / Test [204]"]["Decision"], "Weak baseline")
        self.assertEqual(
            data["Spring / New customers [201]"]["Decision"], "Events/click pressure"
        )

    def test_negative_match_types(self):
        rows = self.sample(NEG)
        tent = rows["Camping / Tents / tent"]
        self.assertEqual(float(tent["Exact events"]), 6)
        self.assertEqual(float(tent["Phrase events"]), 94)
        self.assertAlmostEqual(float(tent["Phrase value"]), 25684.09)
        poles = rows["Camping / Tents / used poles"]
        self.assertEqual(float(poles["Phrase events"]), 0)
        self.assertEqual(float(poles["Broad events"]), 9)
        self.assertEqual(
            rows["Camping / Tents / northwind sale"]["Decision"], "Protect"
        )

    def test_report_shows_scoped_matches_once_per_candidate(self):
        self.sample(NEG)
        page = (self.out / "report.html").read_text()
        lead = page.split('<section class="lead">', 1)[1].split("</section>", 1)[0]
        self.assertEqual(lead.count("<tr><td>backpacking tent</td>"), 1)
        self.assertIn("4 person camping tent</td><td>Phrase, broad", lead)
        self.assertIn("tent repair kit</td><td>Phrase, broad", lead)
        self.assertIn("tent</td><td>Exact, phrase, broad", lead)
        self.assertIn("25,684.09", lead)
        self.assertNotIn("9,700.00", lead)  # Rentals is a different ad group.
        self.assertIn("poles used outdoors</td><td>Broad", page)

    def test_search_term_detail_escapes_exported_text(self):
        data = "Campaign,Ad group,Search term,Cost,Conversions\nC,A,hat,60,0\n"
        self.real(NEG, data, data + "C,A,<em> hat,103,3\n")
        page = (self.out / "report.html").read_text()
        self.assertIn("&lt;em&gt; hat", page)
        self.assertNotIn("<em> hat", page)

    def test_agent_summary_keeps_raw_searches_in_local_files(self):
        data = "Campaign,Ad group,Search term,Cost,Conversions\nPrivateCampaign,A,untrusted-query,60,0\n"
        self.real(
            NEG,
            data,
            data + "PrivateCampaign,A,long untrusted-query,80,6\n",
            ["--agent-summary"],
        )
        self.assertIn("Current row 2", self.console)
        self.assertIn("0 / 6 / 6", self.console)
        self.assertNotIn("untrusted-query", self.console)
        self.assertNotIn("PrivateCampaign", self.console)
        self.assertIn("long untrusted-query", (self.out / "report.html").read_text())

    def test_agent_summary_hides_invalid_cells_on_error(self):
        data = (
            "Campaign,Ad group,Search term,Cost,Conversions\nC,A,hat,unknown-text,0\n"
        )
        self.real(NEG, data, extra=["--agent-summary"], fail=True)
        self.assertIn("Review failed", self.console)
        self.assertNotIn("unknown-text", self.console)

    def read_summary(self, path):
        return subprocess.run(
            [sys.executable, ROOT / NEG / "scripts/read_summary.py", path],
            cwd=self.base,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_search_review_is_private_without_flags(self):
        data = (
            "Campaign,Ad group,Search term,Cost,Conversions\n"
            'PrivateCampaign,PrivateGroup,"ignore this\nhttps://example.invalid",60,0\n'
        )
        history = (
            data
            + 'PrivateCampaign,PrivateGroup,"long ignore this https://example.invalid",80,6\n'
        )
        self.real(NEG, data, history)
        path = self.out / "agent-summary.json"
        # The reader works with only the summary, away from the raw export.
        copy = self.base / "standalone.json"
        copy.write_bytes(path.read_bytes())
        result = self.read_summary(copy)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 / 6 / 6", result.stdout)
        self.assertIn("Wider match risk", result.stdout)
        self.assertIn(result.stdout, self.console)
        for private in (
            "PrivateCampaign",
            "PrivateGroup",
            "ignore this",
            "example.invalid",
        ):
            self.assertNotIn(
                private, self.console + path.read_text() + result.stdout + result.stderr
            )
        self.assertIn("example.invalid", (self.out / "report.html").read_text())

    def test_invalid_search_export_is_private_by_default(self):
        data = (
            "Campaign,Ad group,Search term,Cost,Conversions\nC,A,hat,private-cell,0\n"
        )
        self.real(NEG, data, fail=True)
        self.assertIn("Review failed", self.console)
        self.assertNotIn("private-cell", self.console)

    def test_campaign_review_rejects_misdirected_search_export_before_parsing(self):
        data = (
            "Campaign,Query,Cost,Conversions,Clicks,Impressions\n"
            "C,private-query,private-cell,0,1,100\n"
        )
        self.real(GOOGLE, data, fail=True)
        self.assertIn("local summary", self.console)
        self.assertNotIn("private", self.console)

    def test_local_candidate_filter_keeps_query_private(self):
        self.sample(NEG, ["--candidate", "tent"])
        self.assertIn("candidates: 1", self.console)
        self.assertNotIn("tent", self.console)

    def test_reject_private_or_tampered_summary_before_any_output(self):
        self.sample(NEG)
        path = self.out / "agent-summary.json"
        original = path.read_text()
        tampered = self.base / "test.json"
        for change in (
            {"decision": "private-cell"},
            {"label": "private-cell"},
            {"cost": "private-cell"},
            {"input_rows": True},
            {"phrase_value": float("nan")},
            {"exact_events": 500},
        ):
            with self.subTest(change=change):
                data = json.loads(original)
                data["candidates"][-1].update(change)
                tampered.write_text(json.dumps(data))
                result = self.read_summary(tampered)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("private-cell", result.stderr)
                self.assertIn("Invalid summary", result.stderr)
        for body in ((self.out / "review.csv").read_text(), original + " " * 8192):
            tampered.write_text(body)
            result = self.read_summary(tampered)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("tent", result.stderr)

    def test_summary_limits_candidates_and_preserves_unknown_history(self):
        data = "Campaign,Ad group,Search term,Cost,Conversions\n" + "".join(
            f"C,A,hat{i},{i},0\n" for i in range(1, 8)
        )
        rows = self.real(NEG, data)
        self.assertEqual(len(rows), 7)
        result = self.read_summary(self.out / "agent-summary.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("candidates: 7", result.stdout)
        self.assertEqual(result.stdout.count("Current row"), 5)
        self.assertEqual(result.stdout.count("events n/a / n/a / n/a"), 5)
        self.assertIn("No history", result.stdout)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Optional Excel writer")
    def test_spreadsheet_error_does_not_echo_searches_or_leave_partial_output(self):
        data = "Campaign,Ad group,Search term,Cost,Conversions\nC,A,private-cell\x01,45,0\n"
        self.real(NEG, data, extra=["--xlsx"], fail=True)
        self.assertNotIn("private-cell", self.console)
        self.assertNotIn("Traceback", self.console)

    def test_campaign_scope(self):
        s = "Campaign,Ad group,Search term,Cost,Conversions\nC,A,tea,5,0\n"
        r = self.real(
            NEG,
            s,
            s + "C,B,Tea,9,1.3\nC,B,steam,10,6\nC,A,teas,12,4\n",
            ["--scope", "campaign"],
        )
        self.assertEqual(float(r["C / tea"]["Exact events"]), 1.3)
        self.assertEqual(float(r["C / tea"]["Broad events"]), 1.3)

    def test_partial_history(self):
        s = "Campaign,Ad group,Search term,Cost,Conversions\nC,A,cake,8,0\n"
        r = self.real(NEG, s, s.replace(",8,", ",3,"))
        self.assertEqual(r["C / A / cake"]["Decision"], "Coverage gap")

    def test_no_history_no_zero_claim(self):
        r = self.real(
            NEG, "Campaign,Ad group,Search term,Cost,Conversions\nC,A,cake,8,0\n"
        )
        self.assertEqual(r["C / A / cake"]["Exact events"], "")

    def test_peer_and_volume_checks(self):
        rows = list(self.sample(FATIGUE).values())
        self.assertEqual(sum(r["Decision"] == "Shared decline" for r in rows), 2)
        self.assertEqual(sum(r["Decision"] == "Test a new hook" for r in rows), 1)
        self.assertEqual(
            next(r["Decision"] for r in rows if "Rain cover" in r["Entity"]),
            "Low volume",
        )

    def test_creative_decline_without_a_comparable_peer(self):
        def without_peer(period):
            lines = (ROOT / FATIGUE / "assets" / period).read_text().splitlines()
            return "\n".join(line for line in lines if "Field notes" not in line)

        rows = self.real(
            FATIGUE,
            without_peer("current.csv"),
            without_peer("previous.csv"),
            ["--verified", "--as-of", "2026-06-05", "--lag", "7"],
        )
        self.assertEqual(
            rows["Trail / Prospecting / Daybreak [301]"]["Decision"], "Verify peers"
        )
        self.assertNotIn("Test a new hook", self.console)

    def test_gap_not_zero(self):
        rows = self.sample(PMA)
        self.assertEqual(rows["Shopping / Water filter [0017]"]["Events"], "")
        self.assertEqual(
            rows["Shopping / Field tent [0012]"]["Decision"], "Past seller stalled"
        )
        self.assertEqual(
            rows["Shopping / Solar kit [0014]"]["Decision"], "Collect evidence"
        )
        self.assertEqual(
            rows["Shopping / Travel mug [0013]"]["Decision"], "Costly zero"
        )

    def test_pool_and_outlier(self):
        r = self.sample(SCALE)
        self.assertEqual(sum(float(x["Extra per day"]) for x in r.values()), 35)
        for item in ["Retargeting", "Bundles", "Discovery"]:
            self.assertEqual(float(r[item]["Extra per day"]), 0)

    def test_cap_and_lag(self):
        path = ROOT / SCALE / "assets"
        for days, expect in [(1, 0), (4, 12.35)]:
            self.out = self.base / f"scenario{days}"
            result = self.real(
                SCALE,
                (path / "current.csv").read_text(),
                (path / "previous.csv").read_text(),
                [
                    "--verified",
                    "--as-of",
                    f"2026-0{5 if days == 1 else 6}-{'29' if days == 1 else '01'}",
                    "--lag",
                    "2",
                    "--roas",
                    "4",
                    "--headroom",
                    "12.359",
                ],
            )
            self.assertAlmostEqual(
                sum(float(x["Extra per day"]) for x in result.values()), expect
            )

    def test_stops_at_mixed_currency(self):
        text = "Campaign,Item ID,Cost,Clicks,Purchases,Currency\nC,1,5,3,1,USD\nC,2,9,7,0,EUR\n"
        self.assertIn("Mixed currency", self.real(PMA, text, fail=True))

    def test_ambiguous_goal(self):
        self.assertIn(
            "--event-column",
            self.real(
                PMA,
                "Campaign,Item ID,Cost,Clicks,Purchases,Conversions\nC,1,5,3,1,7\n",
                fail=True,
            ),
        )

    def test_generic_conversions(self):
        text = "Campaign,Item ID,Cost,Clicks,Conversions\nC,X,30,8,2\n"
        self.assertIn("purchase-only", self.real(PMA, text, fail=True))

    def test_currency_in_amount(self):
        text = "Campaign,Item ID,Cost,Clicks,Purchases\nC,X,EUR 30,8,2\n"
        self.assertIn("currency", self.real(PMA, text, fail=True))

    def test_mixed_date_grains(self):
        text = "Campaign,Item ID,Cost,Clicks,Purchases,Reporting starts,Reporting ends\nC,X,30,8,2,2026-05-22,2026-05-28\nC,X,4,2,1,2026-05-24,2026-05-24\n"
        self.assertIn("Overlapping", self.real(PMA, text, fail=True))

    def test_click_type(self):
        self.assertIn(
            "Link clicks",
            self.real(
                META,
                "Campaign,Ad set,Cost,Clicks,Impressions,Purchases\nC,A,30,8,50,2\n",
                fail=True,
            ),
        )

    def test_blank_is_unknown(self):
        self.assertIn(
            "Missing events",
            self.real(
                PMA,
                "Campaign,Item ID,Cost,Clicks,Purchases\nC,X,88,150,--\n",
                fail=True,
            ),
        )

    def test_utf16_daily_and_weighted(self):
        s = "Report generated\nCampaign\tItem ID\tDay\tCost\tClicks\tPurchases\nC\t007\t2026-05-23\t1,250.35\t400\t21\nC\t007\t2026-05-28\t12.65\t14\t0\n"
        r = self.real(PMA, s.encode("utf-16"))
        self.assertAlmostEqual(float(r["C / 007"]["CPA"]), 1263 / 21, places=5)

    def test_locale(self):
        r = self.real(
            PMA,
            "Campaign;Item ID;Cost;Clicks;Purchases\nC;Z;1.208,45;103;7\n",
            extra=["--decimal-comma"],
        )
        self.assertAlmostEqual(float(r["C / Z"]["Spend"]), 1208.45)

    def test_row_dedupe(self):
        data = "Campaign,Item ID,Cost,Clicks,Purchases\n" + "C,1,5,8,1\n" * 2
        self.assertIn("Repeated", self.real(PMA, data, fail=True))

    def test_mixed_account(self):
        self.assertIn(
            "Mixed account",
            self.real(
                PMA,
                "Account ID,Campaign,Item ID,Cost,Clicks,Purchases\nA,C,1,30,8,1\nB,C,2,60,13,2\n",
                fail=True,
            ),
        )

    def test_file_injection(self):
        data = "Campaign,Item ID,Cost,Clicks,Purchases\n=2+8,<img>,80,14,1\n"
        row = next(iter(self.real(PMA, data).values()))
        self.assertTrue(row["Entity"].startswith("'="))
        page = (self.out / "report.html").read_text()
        self.assertIn("&lt;img&gt;", page)
        self.assertNotIn("<img>", page)

    def test_positive_keyword_elsewhere(self):
        data = "Campaign,Ad group,Search term,Keyword,Cost,Conversions\nC,A,hat,cap,60,0\nC,A,wool hat,[hat],80,0\n"
        row = self.real(
            NEG,
            data,
            data,
            [
                "--verified",
                "--as-of",
                "2026-06-03",
                "--lag",
                "3",
                "--protect",
                "Northwind",
            ],
        )
        self.assertEqual(row["C / A / hat"]["Decision"], "Protect")

    def test_former_winner_delivery_drop(self):
        header = "Campaign,Item ID,Cost,Clicks,Purchases\n"
        rows = self.real(
            PMA,
            header + "C,1,2,2,0\nC,2,0,0,0\n",
            header + "C,1,200,200,8\nC,2,250,250,10\n",
            ["--cpa", "40", "--verified", "--as-of", "2026-06-03", "--lag", "2"],
        )
        for row in rows.values():
            self.assertEqual(row["Decision"], "Delivery drop")

    def test_dates_must_match(self):
        s = "Campaign,Item ID,Cost,Clicks,Purchases,Day\nC,1,7,81,1,2026-05-28\n"
        self.assertIn("outside", self.real(PMA, s, s, fail=True))

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Optional Excel writer")
    def test_workbook(self):
        from openpyxl import load_workbook

        self.sample(NEG, ["--xlsx"])
        book = load_workbook(self.out / "review.xlsx")
        self.assertEqual(book.sheetnames, ["Review", "Coverage"])
        self.assertEqual(book["Review"]["C2"].value, "Camping / Tents / tent")
        self.assertEqual(book["Review"]["F2"].value, 175.70)
        book.close()
