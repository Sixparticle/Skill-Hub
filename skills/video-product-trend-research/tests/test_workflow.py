"""Run from this skill's directory: python -B -m unittest discover -s tests."""
import json
import re
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.render_report import render
from scripts.screen import screen, stamp

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    text = (ROOT / "references" / name).read_text(encoding="utf-8")
    return json.loads(re.search(r"```json\n(.*?)\n```", text, re.S).group(1))


def batch(rows):
    return screen(map(json.dumps, rows), stamp("2026-12-30T00:00:00Z"), 90)


class WorkflowTests(unittest.TestCase):
    def test_eligibility(self):
        v = example("sampling.md")
        result = batch([v, v, dict(v, pool="targeted"), dict(v, id=100),
                        dict(v, published="2025-12-10T00:00:00Z"),
                        dict(v, published="3 weeks ago"), dict(v, views=None)])
        self.assertEqual(result["valid"], 1)
        self.assertEqual(sum(result["excluded"].values()), 6)
        item = result["items"][0]
        self.assertEqual(item["video"]["id"], "9000000000000000001")
        self.assertIn("rate:saves", item["signals"])
        self.assertNotIn("p95", item["controls"]["views"])

    def test_control_and_platform_separation(self):
        v = example("sampling.md")
        peers = [dict(v, id=str(i), pool="control", views=10000+i) for i in range(100)]
        result = batch([v, dict(v, kind="shorts"), dict(v, kind="long"), *peers])
        self.assertEqual(result["valid"], 102)
        self.assertIn("p99:views", result["items"][0]["signals"])
        self.assertEqual(result["items"][1]["controls"]["views"]["n"], 0)
        self.assertEqual(batch([v, *peers[:40]])["items"][0]["controls"]["views"]["p95"], 10037)

    def test_zero_and_missing(self):
        v = dict(example("sampling.md"), views=0, likes=0, comments=None,
                 shares=None, saves=None, baseline=0)
        self.assertEqual(batch([v])["nominated"], 0)
        self.assertEqual(batch([dict(v, likes=None)])["valid"], 0)
        self.assertEqual(batch([dict(v, views=10000, baseline=1000)])["nominated"], 1)

    def test_catalogue(self):
        report = example("report.md")
        with TemporaryDirectory() as d:
            root = Path(d)
            p = report["products"][0]
            p["name"] = "<script>alert(1)</script>"
            self.assertNotIn("<script>", render(report, root))
            bad = deepcopy(report)
            bad["products"][0]["videos"][0]["url"] = "javascript:alert(1)"
            with self.assertRaises(ValueError):
                render(bad, root)
            with self.assertRaises(ValueError):
                render(dict(report, products=[p, p]), root)
            self.assertIn("本批暂无", render(dict(report, products=[]), root))

    def test_local_links(self):
        for file in ROOT.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", file.read_text(encoding="utf-8")):
                if "://" not in link:
                    self.assertTrue((file.parent / link.split("#")[0]).is_file(), link)
