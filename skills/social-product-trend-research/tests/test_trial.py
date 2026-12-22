"""Regression tests using only generated local data and Python's standard library."""
import json
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import archive_history
import expansion_scorecard as score
import trial_history as hist
from trial_metrics import balance
from compare_trials import compare
from evaluate_problem_heat import evaluate_problem
from review_queue import agreement, stratified

START = "2026-01-01T00:00:00+00:00"
END = "2026-01-31T00:00:00+00:00"


def row(i, **changes):
    x = dict(platform="Reddit", kind="post", id=str(i), author="person", source="group", request="r1",
             url=f"https://example.org/p/{i}", body="I jammed a zipper", published_at=END)
    return {**x, **changes}


def req(i, **changes):
    return dict(dict(name=f"r{i}", endpoint="reddit.list", meta={"charged_micro": 1000},
                     phase="discovery", status="ok", attempt_no=i), **changes)


class Trial(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.a = SimpleNamespace(format="auto", history=None, previous_run=None, archive_index=None,
                                 review=None, window_start=None, window_end=None, segment_days=None,
                                 screening_audit=None, queue_output=None, run_id="live", budget=3, reserve=1.5,
                                 target=30000)
        self.put("coverage-plan.json", dict(window_start=START, window_end=END))
        self.put("samples.jsonl", [row(1)])
        self.put("requests.jsonl", [req(1)])

    def put(self, filename, data):
        p = self.d / filename
        raw = "\n".join(map(json.dumps, data)) if filename.endswith("jsonl") else json.dumps(data)
        p.write_text(raw, encoding="utf-8")
        return p

    def card(self):
        return score.evaluate(self.d, self.a)

    def snapshot(self):
        self.db = self.d / "hist.sqlite3"
        with sqlite3.connect(self.db) as db:
            db.executescript(archive_history.SCHEMA)
            for run, date in (("earlier", START), ("live", END), ("other", END), ("later", "2027-01-01T00:00Z")):
                db.execute("INSERT INTO runs VALUES(?,?,?,NULL,?)", (run, date, "d", run))
                db.execute("INSERT INTO samples VALUES(?,?,NULL,NULL,?)", ("reddit", run, run))
        db.close()
        snap = hist.build(self.db, current="live", problems=["last"])
        self.a.history = self.put("frozen.json", snap)
        return snap

    def reviewed(self):
        snap = self.snapshot()
        problem = dict(problem_id="zipper", scenario="morning", task="close bag", obstacle="lining jams",
                       decision="eligible", origin="new", intervention="guide", test="no jams",
                       votes=[dict(reviewer=x, decision="eligible") for x in ("r", "s")],
                       evidence=[dict(platform="Reddit", id="1", quote="jammed a zipper")],
                       forms=[dict(id=str(i), status="proposed") for i in range(2)])
        return dict(mode="live", history_key=snap["fingerprint"], frozen=True, blind=True, review_complete=True,
                    cohort_protocol="global", rule_version="v1", reading_protocol="all", ids_harmonized=True,
                    reviewer_type="human", experiment="trial", variant="a", problems=[problem])

    def test_window_and_denominators(self):
        self.put("samples.jsonl", [row(1), row(2, published_at=START), row(3, published_at="yesterday", inwin=True),
            row(4, author="[deleted]"), row(5, body=""), row(6, kind="comment"), row(7, id="")])
        self.a.window_start, self.a.window_end = "2026-01-24T00:00:00Z", END
        c = self.card()
        self.assertEqual(c["date_grid"]["Reddit"]["counts"], [4])
        self.assertEqual(c["ready_date_grid"]["Reddit"]["counts"], [1])
        self.assertEqual(c["funnel"]["screening_ready"], 1)
        self.assertEqual(c["funnel"]["raw_rows"], 6)
        self.assertEqual(c["funnel"]["comments_in_window"], 1)
        self.assertEqual(c["funnel"]["unverified_marked_in_window"], 1)
        self.assertEqual(c["problems"]["primary"], None)

    def test_legacy_deleted_author_and_unknown(self):
        self.a.format = "legacy"
        data = [row(i, date=END, sequence=1, date_basis="timestamp") for i in (1, 2)]
        for x in data:
            del x["author"]
        self.put("sample-index.json", data)
        self.put("summary.json", dict(window_utc=[START, END]))
        self.put("request-audit.json", [dict(sequence=1, endpoint="reddit.list", micro=2)])
        self.assertEqual(self.card()["funnel"]["screening_ready"], 0)
        self.put("screening-full-input.json", [dict(data[0], author="p"), dict(data[1], author="[deleted]")])
        self.assertEqual(self.card()["funnel"]["screening_ready"], 1)

    def test_dedup_link_material_and_valid_version(self):
        self.put("samples.jsonl", [row(1, body=""), row(2, url="https://example.org/p/1?utm_source=x", material_id="m"),
                                    row(3, platform="TikTok", material_id="m"), row(4)])
        r = self.card()["funnel"]
        self.assertEqual((r["dedup_in_window"], r["screening_ready"], r["loss_reasons"]), (2, 2, {}))

    def test_history_excludes_equal_and_future(self):
        s = self.snapshot()
        self.assertEqual(s["run_ids"], ["earlier"])
        self.put("samples.jsonl", [row("earlier"), row("other"), row("later")])
        self.assertEqual(self.card()["archive_overlap"]["overlap"], 1)
        with self.assertRaises(ValueError):
            hist.build(self.db, current="typo")
        s["prior"] = []
        self.put("frozen.json", s)
        with self.assertRaises(ValueError):
            self.card()

    def test_charges_and_reserves(self):
        self.assertEqual(balance([dict(micro=250, maximum=500), dict(micro=None, maximum=20)],
                                 1000, 500)["available_micro"], 230)
        self.put("requests.jsonl", [req(1), req(2, phase="targeted", meta={})])
        c = self.card()["budget"]
        self.assertIsNone(c["available_micro"])
        self.assertIsNone(c["all_phase_charged_usd"])
        self.put("requests.jsonl", [req(1), req(2, phase="targeted", meta=dict(charged_micro=3000))])
        self.assertEqual(self.card()["budget"]["available_micro"], 1496000)

    def test_batches_no_claim_before_reading(self):
        self.put("requests.jsonl", [req(i) for i in range(1, 154)])
        batches = self.card()["checkpoints"]
        self.assertEqual([v["end"] for v in batches], [100, 150, 153])
        self.assertTrue(all(x["independent"] is None for x in batches))

    def test_problem_and_form_counts(self):
        x = self.reviewed()
        self.a.review = self.put("review.json", x)
        out = self.card()
        self.assertEqual((out["problems"]["primary"], out["problems"]["forms"]), (1, 2))
        x["problems"][0]["votes"] = []
        self.put("review.json", x)
        self.assertIsNone(self.card()["problems"]["primary"])
        x["problems"][0]["origin"] = "historical_rescreen"
        x["mode"] = "rescreen"
        self.put("review.json", x)
        self.assertEqual(self.card()["problems"]["eligible_by_origin"], {"historical_rescreen": 1})
        self.assertIsNone(self.card()["problems"]["primary"])

    def test_unsupported_claims_rejected(self):
        x = self.reviewed()
        x["problems"][0]["problem_id"] = "last"
        self.a.review = self.put("review.json", x)
        with self.assertRaises(ValueError):
            self.card()
        x["problems"][0]["problem_id"] = "new"
        self.put("samples.jsonl", [row(1, kind="comment")])
        x["problems"][0]["in_report"] = True
        self.put("review.json", x)
        with self.assertRaises(ValueError):
            self.card()
        x["problems"][0]["in_report"] = False
        x["problems"][0]["evidence"][0]["quote"] = "never said"
        self.put("review.json", x)
        with self.assertRaises(ValueError):
            self.card()

    def test_report_votes_and_candidate_votes_are_separate(self):
        x = self.reviewed()
        x.update(frozen_candidate_ids=["zipper"], frozen_report_ids=["zipper"], posts_read=1)
        self.a.review = self.put("review.json", x)
        q = self.card()["problems"]["quality"]
        self.assertEqual(q["candidate"]["precision"], 1)
        self.assertIsNone(q["report"]["precision"])
        x["problems"][0].update(report_votes=[dict(reviewer=r, decision="excluded") for r in ("p","q")],
                                report_decision="excluded")
        self.put("review.json", x)
        self.assertEqual(self.card()["problems"]["quality"]["report"]["precision"], 0)
        x["problems"][0]["votes"][0]["reviewer"] = " S "
        self.put("review.json", x)
        self.assertIsNone(self.card()["problems"]["primary"])

    def test_panel_must_be_covered(self):
        entries = [dict(kind="comment", thread="thread", author=str(i), published_at=END) for i in range(10)]
        sample = dict(evidence=entries, resonance_panel=dict(sampled_threads=["thread"],
                      peer_peak_commenters=[0]*20), resonance_covered=False)
        self.assertEqual(evaluate_problem({"Reddit": sample}, hist.timestamp(END))["level"], "pending")
        sample["resonance_covered"] = True
        self.assertEqual(evaluate_problem({"Reddit": sample}, hist.timestamp(END))["level"], "hot")

    def test_paired_comparison(self):
        x = self.reviewed()
        self.a.review = self.put("review.json", x)
        first = self.card()
        x["variant"] = "b"
        self.put("review.json", x)
        self.assertIsNone(compare(first, self.card())["net"])
        self.a.run_id = "second"
        other = self.card()
        self.assertEqual(compare(first, other)["net"], 0)
        other["budget"]["charged_micro"] += 1
        self.assertIsNone(compare(first, other)["net"])

    def test_random_audit_and_agreement(self):
        rows = [dict(platform="TikTok", id=str(i), state="unread", band=i%3) for i in range(40)]
        sample = stratified(rows, 15, 42)
        self.assertEqual(sample, stratified(rows[::-1], 15, 42))
        self.assertAlmostEqual(sum(r["weight"] for r in sample), 40)
        self.assertEqual(agreement([(1, 1), (0, 0)])["kappa"], 1)
        self.assertIsNone(agreement([(1, 1)])["kappa"])

    def test_heat_deficit_is_separate_from_rating(self):
        inp = dict(evidence=[dict(kind="post", thread=str(i), author=str(i), published_at=END) for i in range(8)])
        outcome = evaluate_problem({"Reddit": inp}, hist.timestamp(END))
        self.assertEqual(outcome["level"], "pending")
        self.assertEqual(outcome["platforms"]["Reddit"]["gaps"]["spread_peers_p90_p95"], [20, 40])

    def test_archive_materials_and_link_consistency(self):
        data = dict(run_id="demo", as_of=END, directory=str(self.d), directions=[],
                    samples=[dict(id="a", url="https://example.org/a", material_id="shared",
                                  file="samples.jsonl", platform="Reddit") for _ in range(2)],
                    problem_links=[dict(problem_id="p", url="https://example.org/a", platform="Reddit")])
        db = self.d / "archive.sqlite"
        archive_history.record(db, self.put("manifest.json", data))
        with sqlite3.connect(db) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM sample_materials").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT * FROM problem_links").fetchone()[3], "a")
        con.close()
        data["run_id"] = "another"
        data["problem_links"][0]["id"] = "wrong"
        with self.assertRaisesRegex(ValueError, "unknown sample"):
            archive_history.record(db, self.put("manifest.json", data))
        data["samples"][1]["material_id"] = "different"
        with self.assertRaisesRegex(ValueError, "conflicting material"):
            archive_history.record(db, self.put("manifest.json", data))

    def test_queue_default_and_exploratory_ranks(self):
        self.put("samples.jsonl", [row(1, body="Hi", screening_score=10),
                                    row(2, body="I tried to repair my broken zipper", screening_score=1)])
        self.a.queue_output = self.d/"ranked.jsonl"
        self.assertEqual(self.card()["queue_order"], "archived")
        first = next(score.lines(self.a.queue_output))
        self.assertEqual((first["archived_rank"], first["priority_rank"]), (1, 2))
        self.a.queue_order = "priority"
        self.card()
        self.assertEqual(next(score.lines(self.a.queue_output))["id"], "2")
        self.put("samples.jsonl", [row(1, score=42)])
        self.a.queue_order = "auto"
        self.assertEqual(self.card()["queue_order"], "arrival")

    def test_parent_link_does_not_merge_comments(self):
        self.put("samples.jsonl", [row(i, kind="comment", url=None, parent_url="https://example.org/p")
                                    for i in (1, 2, 2)])
        c = self.card()
        self.assertEqual(c["funnel"]["comments_in_window"], 2)
        self.assertEqual(c["checkpoints"][0]["comments"], 2)

    def test_discovery_requires_original_quote(self):
        x = self.reviewed()
        self.a.review = self.put("review.json", x)
        self.put("requests.jsonl", [req(1), req(2, phase="targeted")])
        self.put("samples.jsonl", [row(1, body="A zipper"), row(1, request="r2")])
        with self.assertRaisesRegex(ValueError, "solely"):
            self.card()
        self.put("samples.jsonl", [row(1, kind="comment"), row(2, request="r2")])
        self.assertEqual(self.card()["problems"]["comment_only_ids"], ["zipper"])

    def test_charge_fallback_and_youtube_time(self):
        self.put("requests.jsonl", [req(1, meta={}, _treg={"charged_micro": 70})])
        self.put("samples.jsonl", [row(1, platform="YouTube", date_basis="relative_time"),
                                    row(2, platform="YouTube", date_basis=None),
                                    row(3, platform="YouTube", date_verified=True)])
        c = self.card()["funnel"]
        self.assertEqual((c["screening_ready"], c["charged_micro"]), (1, 70))


if __name__ == "__main__":
    unittest.main()
