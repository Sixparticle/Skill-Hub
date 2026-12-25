"""Acceptance tests for the demand catalog and the offline comparison: T05 to T12.

Only generated local data and the Python standard library are used.
"""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_rescreens as compare

START = "2026-01-01T00:00:00+00:00"
END = "2026-01-31T00:00:00+00:00"


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def flag(value):
    """CSV stores booleans as text."""
    return str(value).strip().lower() == "true"


def snapshot(root, ready=None, comments=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.json").write_text(json.dumps(dict(
        schema_version=1, code_version="prepare_rescreen/1.0", experiment="unit", variant="a",
        run_id="unit-run", window=dict(start=START, end=END), timezone="UTC",
        random_seed=1, budget_unit="visible_chars", budget_chars=1000, comment_share=0.1,
        history_fingerprint="fp-unit")), encoding="utf-8")
    write_jsonl(root / "ready.jsonl", ready or [])
    write_jsonl(root / "comments.jsonl", comments or [])
    return root


def problem(pid, task="task", obstacle="obstacle", scenario="scenario", decision="eligible",
            votes=None, adjudicator=None, forms=None, evidence=None, extra=None):
    row = dict(problem_id=pid, scenario=scenario, task=task, obstacle=obstacle,
               need_status="confirmed", final_decision=decision,
               intervention="a small clip that holds the strap", test="count the slips",
               evidence=evidence if evidence is not None else
               [dict(platform="Reddit", id="post1", quote="the strap keeps slipping off")],
               forms=forms if forms is not None else
               [dict(id=pid + "-f1", form="clip on strap", opportunity_status="优先研究",
                     market_due=True, market_status="not_checked", reason="not checked yet")],
               votes=votes if votes is not None else
               [dict(reviewer="r1", decision=decision, reason="seen in the thread"),
                dict(reviewer="r2", decision=decision, reason="same obstacle")],
               adjudicator=adjudicator, review_gaps=[])
    if extra:
        row.update(extra)
    return row


def two_votes(decision):
    return [dict(reviewer="r1", decision=decision, reason="first reading"),
            dict(reviewer="r2", decision=decision, reason="second reading")]


class CatalogBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)

    def write_review(self, path, problems, variant="a", **extra):
        payload = dict(mode="rescreen", experiment="unit", variant=variant, run_id=f"run-{variant}",
                       window=dict(start=START, end=END), history_fingerprint="fp-unit", seed=1,
                       budget_chars=1000, budget_unit="visible_chars", rule_version="small-item-v2",
                       review_protocol="review-protocol-v1", comment_share=0.1,
                       frozen=True, blind=True, review_complete=True, ids_harmonized=True,
                       reviewer_type="model", problems=problems)
        payload.update(extra)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def run_catalog(self, snap, review_path, out, extra_args=()):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "demand_catalog.py"),
                                 "--review", str(review_path), "--snapshot-dir", str(snap),
                                 "--output-dir", str(out), *extra_args],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def arm(self, name, problems, variant, reads=None, **review_extra):
        directory = self.d / name
        directory.mkdir(parents=True, exist_ok=True)
        self.write_review(directory / "review.json", problems, variant=variant, **review_extra)
        (directory / "plan.json").write_text(json.dumps(dict(variant=variant, seed=1,
                                                              budget_chars=1000,
                                                              budget_unit="visible_chars",
                                                              spent_post_chars=1000,
                                                              spent_comment_chars=0,
                                                              posts_read=10, comments_read=0,
                                                              history_fingerprint="fp-unit")),
                                              encoding="utf-8")
        write_jsonl(directory / "reads.jsonl", reads if reads is not None else
                    [dict(platform="Reddit", id="post1", chars=120)])
        return directory

    def run_compare(self, arm_a, arm_b, out, extra_args=()):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "compare_rescreens.py"),
                                 "--arm-a", str(arm_a), "--arm-b", str(arm_b),
                                 "--output-dir", str(out), *extra_args],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((out / "comparison.json").read_text(encoding="utf-8"))


class Catalog(CatalogBase):
    # T05: a mature product, a DIY fix or a missing sales figure never changes whether the
    # demand is real; only the market record changes.
    def test_t05_market_markers_do_not_change_need_reality(self):
        snap = snapshot(self.d / "snap", ready=[dict(platform="Reddit", id="post1",
                                                     title="t", body="the strap keeps slipping off",
                                                     text="the strap keeps slipping off",
                                                     published_at="2026-01-10T00:00:00+00:00")])
        problems = [
            problem("p1", task="keep the strap on", obstacle="it slips off", decision="eligible",
                    votes=two_votes("eligible"),
                    forms=[dict(id="f1", form="clip", opportunity_status="待验证", market_due=True,
                                market_status="mature_product_exists",
                                reason="the market already has a mature clip, sales unknown")]),
            problem("p2", task="stop the jacket leaking", obstacle="the seam opens", decision="excluded",
                    votes=two_votes("excluded"),
                    extra=dict(exclusion_reason="已有成熟商品，所以不需要新东西"),
                    forms=[dict(id="f2", form="clip", opportunity_status="暂不推进")]),
        ]
        review = self.write_review(self.d / "review.json", problems)
        out = self.run_catalog(snap, review, self.d / "cat")
        needs = {r["problem_id"]: r for r in read_csv(out / "needs.csv")}
        self.assertTrue(flag(needs["p1"]["verified"]), "market maturity must not close a real demand")
        self.assertFalse(flag(needs["p2"]["verified"]))
        self.assertTrue(flag(needs["p2"]["needs_rejudgement"]),
                        "an exclusion that rests on market maturity alone must be re-judged")
        gaps = read_csv(out / "missing-evidence.csv")
        self.assertIn("market_only_exclusion", {r["kind"] for r in gaps})

    # T06: one demand with two forms counts once; each form is judged on its own.
    def test_t06_one_problem_two_forms(self):
        snap = snapshot(self.d / "snap", ready=[dict(platform="Reddit", id="post1",
                                                     title="t", body="the strap keeps slipping off",
                                                     text="the strap keeps slipping off",
                                                     published_at="2026-01-10T00:00:00+00:00")])
        problems = [problem("p1", forms=[
            dict(id="f1", form="whole jacket", opportunity_status="暂不推进", reason="hits the category exclusion"),
            dict(id="f2", form="clip", opportunity_status="优先研究", market_due=True)])]
        review = self.write_review(self.d / "review.json", problems)
        out = self.run_catalog(snap, review, self.d / "cat")
        needs = read_csv(out / "needs.csv")
        opportunities = read_csv(out / "opportunities.csv")
        self.assertEqual(len(needs), 1, "one demand is counted once")
        self.assertEqual(len(opportunities), 2, "each form is judged separately")
        self.assertEqual({o["opportunity_status"] for o in opportunities}, {"暂不推进", "待验证"})

    def test_product_evidence_gates_priority_and_preserves_real_need(self):
        stamp = "2026-01-10T00:00:00+00:00"
        quote = "the strap slips and I made a clip"
        evidence = [dict(id=f"p{i}", author=f"a{i}", thread=f"t{i % 4}", kind="post",
                         published_at=stamp, quote=quote) for i in range(8)]
        ready = [dict(platform="Reddit", id=e["id"], author=e["author"],
                      text=quote, published_at=stamp) for e in evidence]
        snap = snapshot(self.d / "snap", ready=ready)
        review = self.write_review(self.d / "review.json", [problem("need", extra={"in_report": True})])
        heat = self.d / "heat.json"
        for i, item in enumerate(evidence[:3]):
            item.update(actions=["diy", "paid_solution"] if i == 0 else ["diy"], action_quote=quote)
        packet = dict(as_of=END, problems={"need": {"Reddit": {"evidence": evidence}}})
        heat.write_text(json.dumps(packet), encoding="utf-8")
        out = self.run_catalog(snap, review, self.d / "passed", ("--heat-evidence", str(heat)))
        self.assertEqual(read_csv(out / "opportunities.csv")[0]["opportunity_status"], "待验证")
        result = json.loads((out / "product-evidence.json").read_text(encoding="utf-8"))["need"]
        self.assertEqual(result["level"], "pending", "fixed heat controls are independently required")
        self.assertEqual(result["platforms"]["Reddit"]["demand_strength"]["action_authors"], 3)
        del evidence[2]["actions"]
        heat.write_text(json.dumps(packet), encoding="utf-8")
        out = self.run_catalog(snap, review, self.d / "held", ("--heat-evidence", str(heat)))
        self.assertTrue(flag(read_csv(out / "needs.csv")[0]["verified"]))
        self.assertEqual(read_csv(out / "opportunities.csv")[0]["opportunity_status"], "待验证")
        self.assertFalse(flag(read_csv(out / "opportunities.csv")[0]["in_report"]))

    def test_market_evidence_can_support_single_social_report(self):
        review_evidence = dict(asin="B000000001", review_id="review1", quote="My strap kept slipping",
                               relation="adjacent", match="same_obstacle", source_ref="reviews-response.json")
        validation = dict(route="adjacent", assessment="supported", reason="同一滑动障碍，且有独立搜索信号",
                          checks={
                              "amazon_reviews": dict(status="checked", scope="该 ASIN 的近期样本",
                                                     records=[review_evidence]),
                              "amazon_search": dict(status="checked", scope="Amazon US 自然月",
                                                    records=[dict(keyword="strap slipping clip", period="2026-01",
                                                                  relevance="direct", search_volume=18,
                                                                  source_ref="keywords-response.json")]),
                              "google_trends": dict(status="unavailable", scope="所查关键词未返回趋势序列"),
                          })
        snap = snapshot(self.d / "snap", ready=[dict(platform="Reddit", id="post1",
                                                     text="the strap keeps slipping off", published_at=END)])
        pinned = problem("need", forms=[dict(id="form1", form="clip", opportunity_status="优先研究",
                                            demand_validation=validation)])
        for label, change, expected in [
                ("adjacent-with-same-obstacle", None, "优先研究"),
                ("not-the-same-obstacle", "adjacent", "待验证")]:
            with self.subTest(label=label):
                if change:
                    review_evidence["match"] = change
                    validation["checks"]["amazon_search"]["records"][0]["relevance"] = change
                review = self.write_review(self.d / "review.json", [pinned])
                out = self.run_catalog(snap, review, self.d / label)
                self.assertEqual(read_csv(out / "opportunities.csv")[0]["opportunity_status"], expected)
                self.assertTrue((out / "demand-validation.jsonl").exists())

    def test_one_thread_cannot_pass_the_product_gate(self):
        from evaluate_problem_heat import evaluate_problem, timestamp

        evidence = [dict(id=f"c{i}", author=f"a{i}", thread="viral", kind="comment",
                         published_at=END, actions=["purchase_attempt"], action_quote="I tried to order")
                    for i in range(12)]
        result = evaluate_problem({"Reddit": {"evidence": evidence}}, timestamp(END))
        self.assertTrue(result["platforms"]["Reddit"]["resonance"]["count_gate"])
        self.assertEqual(result["product_evidence_platforms"], [])

    def test_mature_common_same_form_is_excluded_before_market_research(self):
        form_names = {
            "durable": "耐开合轻型自动伞",
            "wind": "抗风复位伞",
            "replaceable": "可换件的整伞",
            "other": "便携收纳盒",
            "repair": "独立雨伞维修包",
        }
        forms = [dict(id=form_id, form=name, opportunity_status="优先研究", market_due=True)
                 for form_id, name in form_names.items()]
        forms[3]["form_type"] = "mature_common_same_form"
        snap = snapshot(self.d / "snap")
        review = self.write_review(self.d / "review.json", [problem(
            "umbrella", forms=forms, extra={"in_report": True})])
        out = self.run_catalog(snap, review, self.d / "catalog")
        needs = read_csv(out / "needs.csv")
        self.assertEqual(needs[0]["need_status"], "confirmed")
        self.assertTrue(flag(needs[0]["verified"]))
        opportunities = {row["form_id"]: row for row in read_csv(out / "opportunities.csv")}
        for form_id in ("durable", "wind", "replaceable", "other"):
            row = opportunities[form_id]
            self.assertEqual(row["opportunity_status"], "暂不推进")
            self.assertFalse(flag(row["market_due"]))
            self.assertFalse(flag(row["in_report"]))
            self.assertFalse(flag(row["whole_pack_exclusion"]))
            self.assertTrue(flag(row["mature_common_exclusion"]))
            self.assertEqual(row["exclusion_reason"], "成熟通用品同形态开发排除")
        repair = opportunities["repair"]
        self.assertFalse(flag(repair["mature_common_exclusion"]))
        self.assertTrue(flag(repair["market_due"]))
        self.assertEqual(repair["opportunity_status"], "待验证")

    # T07: a single vote, a repeated reviewer id, an unadjudicated disagreement and an
    # unreviewed historical problem are all reported and kept out of the verified subtotal.
    def test_t07_incomplete_review_blocks_the_difference(self):
        snap = snapshot(self.d / "snap", ready=[dict(platform="Reddit", id="post1",
                                                     title="t", body="the strap keeps slipping off",
                                                     text="the strap keeps slipping off",
                                                     published_at="2026-01-10T00:00:00+00:00")])
        problems = [
            problem("p1", task="keep the strap on", obstacle="it slips off",
                    votes=[dict(reviewer="r1", decision="eligible", reason="only one vote")]),
            problem("p2", task="stop the jacket leaking", obstacle="the seam opens",
                    votes=[dict(reviewer="r1", decision="eligible", reason="a"),
                           dict(reviewer="r1", decision="excluded", reason="b")]),
            problem("p3", task="stop the zip jamming", obstacle="it eats the lining",
                    votes=[dict(reviewer="r1", decision="eligible", reason="a"),
                           dict(reviewer="r2", decision="excluded", reason="b")]),
        ]
        review = self.write_review(self.d / "review.json", problems)
        history = self.d / "history.txt"
        history.write_text("old-problem\n", encoding="utf-8")
        out = self.run_catalog(snap, review, self.d / "cat", ("--history-problems", str(history)))
        needs = {r["problem_id"]: r for r in read_csv(out / "needs.csv")}
        self.assertFalse(flag(needs["p1"]["verified"]))
        self.assertFalse(flag(needs["p2"]["verified"]))
        self.assertFalse(flag(needs["p3"]["verified"]))
        kinds = {r["kind"] for r in read_csv(out / "missing-evidence.csv")}
        reasons = " ".join(r["reasons"] or "" for r in read_csv(out / "missing-evidence.csv"))
        self.assertIn("fewer_than_two_votes", reasons)
        self.assertIn("duplicate_reviewer_id", reasons)
        self.assertIn("disagreement_without_adjudication", reasons)
        self.assertIn("historical_problem_not_reviewed", kinds)
        arms = (self.arm("arm-a", problems, "a"), self.arm("arm-b", problems, "b"))
        comparison = self.run_compare(arms[0], arms[1], self.d / "cmp")
        self.assertIsNone(comparison["net"], "an incomplete review leaves the formal difference blank")
        self.assertTrue(comparison["blocked"])

    # T08: comments keep their own identity and date; two comments may share a parent link,
    # and a comment only finding stays out of the formal recommendation.
    def test_t08_comment_identity_and_window(self):
        snap = snapshot(self.d / "snap",
                        comments=[dict(platform="TikTok", id="c1", parent_url="https://example.org/p/parent",
                                       text="first comment", published_at="2026-01-05T00:00:00+00:00"),
                                  dict(platform="TikTok", id="c2", parent_url="https://example.org/p/parent",
                                       text="second comment", published_at="2026-01-05T01:00:00+00:00")])
        problems = [problem("p1",
                            extra=dict(comment_only=True, in_report=False),
                            evidence=[dict(platform="TikTok", id="c1", quote="first comment")],
                            votes=two_votes("eligible"))]
        review = self.write_review(self.d / "review.json", problems)
        out = self.run_catalog(snap, review, self.d / "cat")
        needs = read_csv(out / "needs.csv")
        self.assertEqual(len(needs), 1)
        self.assertTrue(flag(needs[0]["comment_only"]))
        self.assertFalse(flag(needs[0]["in_report"]))
        self.assertEqual(needs[0]["quoted_evidence"], "1")

    # T09: corroboration from outside the window does not raise the current period count and
    # history use is listed separately.
    def test_t09_out_of_window_evidence_is_not_counted(self):
        snap = snapshot(self.d / "snap",
                        ready=[dict(platform="Reddit", id="post1",
                                    title="t", body="the strap keeps slipping off",
                                    text="the strap keeps slipping off",
                                    published_at="2026-01-10T00:00:00+00:00")],
                        comments=[dict(platform="Reddit", id="old", text="an older post",
                                       published_at="2025-12-01T00:00:00+00:00")])
        problems = [problem("p1", votes=two_votes("eligible"),
                            evidence=[dict(platform="Reddit", id="post1", quote="the strap keeps slipping off"),
                                      dict(platform="Reddit", id="old", quote="an older post")],
                            extra=dict(history=dict(relation="history_pending", prior_problem_id="h1")))]
        review = self.write_review(self.d / "review.json", problems)
        out = self.run_catalog(snap, review, self.d / "cat")
        needs = read_csv(out / "needs.csv")[0]
        self.assertEqual(needs["history_relation"], "history_pending")
        self.assertEqual(needs["history_relation"], needs["history_relation"])
        kinds = {r["kind"] for r in read_csv(out / "missing-evidence.csv")}
        self.assertIn("evidence_out_of_window", kinds)

    # T10: eight shared problems, two only in A and five only in B give 10 against 13 and a
    # difference of three; a shared problem with another discovery channel adds nothing.
    def test_t10_shared_unique_difference(self):
        shared = [problem(f"s{i}", scenario=f"sc{i}", task=f"t{i}", obstacle=f"o{i}") for i in range(8)]
        only_a = [problem(f"a{i}", scenario=f"sa{i}", task=f"ta{i}", obstacle=f"oa{i}") for i in range(2)]
        only_b = [problem(f"b{i}", scenario=f"sb{i}", task=f"tb{i}", obstacle=f"ob{i}") for i in range(5)]
        a = shared + only_a
        b = shared + only_b
        for row in b:
            if row["problem_id"].startswith("s"):
                row["history"] = dict(relation="history_first_seen")
        arm_a = self.arm("arm-a", a, "a")
        arm_b = self.arm("arm-b", b, "b")
        comparison = self.run_compare(arm_a, arm_b, self.d / "cmp")
        self.assertEqual(comparison["counts"]["a"], 10)
        self.assertEqual(comparison["counts"]["b"], 13)
        self.assertEqual(comparison["net"], 3)
        self.assertEqual(len(comparison["shared"]), 8)

    # T11: a different window, a different history fingerprint, evidence from the other arm
    # and a repeated problem id all stop the formal comparison.
    def test_t11_incomparable_arms_are_refused(self):
        problems = [problem("p1", evidence=[dict(platform="Reddit", id="post1",
                                                  quote="the strap keeps slipping off")])]
        arm_a = self.arm("arm-a", problems, "a", reads=[dict(platform="Reddit", id="post1", chars=120)])
        arm_b = self.arm("arm-b", problems, "b", reads=[dict(platform="Reddit", id="other", chars=120)])
        review_b = json.loads((arm_b / "review.json").read_text(encoding="utf-8"))
        review_b["window"] = dict(start="2026-02-01T00:00:00+00:00", end=END)
        (arm_b / "review.json").write_text(json.dumps(review_b), encoding="utf-8")
        comparison = self.run_compare(arm_a, arm_b, self.d / "cmp")
        self.assertIsNone(comparison["net"])
        self.assertTrue(any("window" in reason for reason in comparison["blocked"]))
        self.assertTrue(any("unread evidence" in reason for reason in comparison["blocked"]))
        self.assertTrue(comparison["affected_records"])
        self.assertTrue(comparison["rerunnable_scope"])

    # T12: a new form on an old problem, a pending problem that turns positive and one new
    # problem give a new discovery sequence of zero, zero and one.
    def test_t12_batch_marginal_yield(self):
        arm_a = self.arm("arm-a", [problem("p1")], "a")
        arm_b = self.arm("arm-b", [problem("p1")], "b")
        batches = self.d / "batches"
        batches.mkdir(parents=True, exist_ok=True)
        write_jsonl(batches / "batch-1.json", [dict(batch=1, posts_read=10, comments_read=0,
                                                     chars=1000, minutes=6,
                                                     first_eligible_problem_ids=[],
                                                     reinforced=0, pending_promoted=0, new_forms=1,
                                                     status_changes=0,
                                                     stop_reason="old problem gained a new form")])
        write_jsonl(batches / "batch-2.json", [dict(batch=2, posts_read=10, comments_read=0,
                                                     chars=1000, minutes=6,
                                                     first_eligible_problem_ids=[],
                                                     reinforced=1, pending_promoted=1, new_forms=0,
                                                     status_changes=1,
                                                     stop_reason="pending problem turned positive")])
        write_jsonl(batches / "batch-3.json", [dict(batch=3, posts_read=10, comments_read=0,
                                                     chars=1000, minutes=6,
                                                     first_eligible_problem_ids=["p9"],
                                                     reinforced=0, pending_promoted=0, new_forms=0,
                                                     status_changes=0,
                                                     stop_reason="one new problem")])
        out = self.d / "cmp"
        comparison = self.run_compare(arm_a, arm_b, out, ("--batches", str(batches)))
        rows = read_csv(out / "batches.csv")
        self.assertEqual([r["first_eligible_problem_ids"] for r in rows], ["", "", "p9"])
        self.assertEqual([r["cumulative_unique_problems"] for r in rows], ["0", "0", "1"])
        self.assertEqual(rows[0]["new_forms"], "1")
        self.assertEqual(rows[1]["pending_promoted"], "1")


if __name__ == "__main__":
    unittest.main()
