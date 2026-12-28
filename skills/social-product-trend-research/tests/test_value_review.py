"""Offline regression cases. All assertions use invented samples and votes."""
import json
from copy import deepcopy
from datetime import datetime

from test_catalog import CatalogBase, END, read_csv, snapshot, two_votes, write_jsonl
from demand_evidence import merge_problems
from evaluate_problem_heat import evaluate_problem
from prepare_rescreen import build_requests, adapt_samples
from report_quality import form_classification
from trial_metrics import review_problems


def claim(ref="e0"):
    return dict(status="supported", support=[ref], against=[], scope="fixture",
                reason="observed failures", next_check="repeat with other sizes")


def fixture():
    evidence = [dict(id=f"p{i}", evidence_id=f"e{i}", platform="Reddit", type="text",
                     quote="I paid for a clip but it slips daily.", role="firsthand", same_task=True,
                     intent="paid_for_form", intent_quote="I paid for a clip", intent_form_id="f1",
                     summary="购买的夹子每天滑脱。", semantic={"status": "checked"}) for i in range(8)]
    checks = {k: dict(status="checked", scope="synthetic", records=[dict(
        source_ref=k, asin="B00FAKE001", review_id="r", quote="It slips", relation="direct",
        date="2026-01-01", stars=2, conditions="thin edges", reviewed=True,
        failure="slips", outcome="failed", match_reason="same edge",
        match="same_obstacle", keyword="non slip clip", period="2026-01", relevance="direct",
        max_index=5, search_volume=9)]) for k in ("amazon_reviews", "amazon_search", "google_trends")}
    form = dict(id="f1", form="soft clip", opportunity_status="优先研究", scope="eligible",
                solves_obstacle="slips", fit_verified=True, fit_evidence="grips the edge",
                compatibility_limits="thin edges", market_due=True, market_status="verified",
                marketplace="US", checked_at="2026-02-01T00:00:00+00:00", variant="thin",
                selection_reason="fits edge", task_match="thin edge", query="clip",
                market_ref="receipt", match_verified=True, search_scope="US",
                representative_asin="B00FAKE001", purchaseable=True, sales_units=0,
                sales_basis="child 2026-01", next_check="test force",
                us_fit=dict(status="direct", basis="US conditions", ref="e0"),
                H2=claim("amazon_reviews"), H3=claim(), H4=dict(claim(), baseline="lift",
                    benefit="less picking up", burden="wipe clip", test="count drops"),
                demand_validation=dict(route="direct", assessment="supported", checks=checks,
                                       reason="paid and unresolved"))
    return dict(problem_id="desk", scenario="desk", usage_scene="rental", target_object="clip",
                task="secure", obstacle="slipping", need_status="confirmed", H1=claim(),
                final_decision="eligible", votes=two_votes("eligible"), in_report=True,
                evidence=evidence, forms=[form])


class ValueReview(CatalogBase):
    def setUp(self):
        super().setUp()
        self.p = fixture()
        self.f = self.p["forms"][0]
        self.rows = [dict(id=e["id"], platform="Reddit", text=e["quote"], kind="post",
                          url=f"https://example.invalid/{i}", author=f"a{i}", published_at=END)
                     for i, e in enumerate(self.p["evidence"])]
        self.snap = snapshot(self.d / "snapshot", ready=self.rows)
        self.out = self.d / "catalog"

    def export(self, extra=(), args=()):
        path = self.write_review(self.d / "review.json", [self.p, *extra], value_protocol="value-v1")
        self.run_catalog(self.snap, path, self.out, args)
        return json.loads((self.out / "catalog-summary.json").read_text(encoding="utf-8"))

    def test_temperature_is_independent(self):
        self.assertEqual(self.export()["high_value_forms"], 1)
        heat = dict(as_of=END, problems={"desk": {"Reddit": dict(
            evidence=[dict(id=r["id"], quote=r["text"], kind="post", author=r["author"],
                           thread=r["id"], published_at=END) for r in self.rows],
            spread_covered=True, density_panel=dict(eligible_threads=100, matching_threads=8,
                                                    peer_matching_threads=[1] * 20))}})
        path = self.d / "heat.json"
        path.write_text(json.dumps(heat), encoding="utf-8")
        self.f["H2"] = dict(claim(), against=["e1"])
        s = self.export(args=["--heat-evidence", str(path)])
        self.assertEqual((s["hot_needs"], s["high_value_forms"]), (1, 0))
        self.assertEqual(read_csv(self.out / "hot-needs.csv")[0]["problem_id"], "desk")
        self.assertEqual(read_csv(self.out / "high-value.csv"), [])
        self.assertIn("热门需求 · 1", (self.out / "boards.html").read_text(encoding="utf-8"))

    def test_missing_or_unresolved_scope_cannot_qualify(self):
        for scope in ("pending", None, "excluded"):
            self.f["scope"] = scope
            s = self.export()
            self.assertEqual((s["scope_verified_forms"], s["verified_opportunities"]), (0, 0))
            self.assertEqual(s["confirmed_needs"], 1)

    def test_invalid_h1_downgraded_in_both_libraries(self):
        self.p["H1"] = claim("absent")
        s = self.export()
        self.assertEqual(s["hypothesis_counts"]["H1"], {"pending": 1})
        for name in ("needs", "opportunities"):
            self.assertEqual(read_csv(self.out / (name + ".csv"))[0]["H1"], "pending")

    def test_market_completeness(self):
        for status in ("not_checked", "unavailable", "partial", "", None):
            self.f["market_status"] = status
            s = self.export()
            self.assertEqual((s["market_checked"], s["high_value_forms"]), (0, 0))
        self.f["market_status"] = "verified"
        self.f["demand_validation"]["checks"]["google_trends"]["records"] = []
        self.assertEqual(self.export()["market_checked"], 0)

    def test_adjacent_scope_and_sales(self):
        self.f["demand_validation"]["route"] = "adjacent"
        self.assertEqual(self.export()["market_checked"], 0)
        self.f.update(exact_gap="no fit", adjacent_scope="different width")
        self.assertEqual(self.export()["market_checked"], 1)
        self.f["sales_units"] = None
        self.assertEqual(self.export()["market_checked"], 0)

    def test_opportunity_needs_motive_net_benefit_and_local_fit(self):
        for patch in ({"H3": {"status": "mixed"}}, {"H4": claim()}, {"us_fit": {"status": "pending"}}):
            self.p["forms"] = [dict(self.f, **patch)]
            s = self.export()
            self.assertEqual((s["high_value_forms"], s["in_report_opportunities"]), (0, 0))

    def test_merging_does_not_drop_counterevidence_or_new_forms(self):
        other = deepcopy(self.p)
        other.update(problem_id="alt", methods=["workaround"], evidence=other["evidence"][4:])
        other["forms"][0].update(id="f2", scope="pending")
        other["evidence"][0]["role"] = "counterevidence"
        self.p.update(methods=["routine"], evidence=self.p["evidence"][:4])
        s = self.export([other, other])
        self.assertEqual((s["needs_total"], s["opportunities_total"], s["high_value_forms"]), (1, 2, 1))
        merged = json.loads((self.out / "merged-review.json").read_text(encoding="utf-8"))["problems"]
        self.assertEqual(merge_problems(merged), merged)
        self.assertEqual(len(merged[0]["evidence"]), 8)
        self.assertEqual(merged[0]["evidence"][4]["role"], "counterevidence")
        self.assertEqual(merged[0]["methods"], ["routine", "workaround"])

    def test_conflict_requires_review(self):
        other = deepcopy(self.p)
        other["forms"][0]["sales_units"] = 11
        s = self.export([other])
        self.assertEqual((s["merge_conflicts"], s["high_value_forms"]), (1, 0))

    def test_visual_evidence_separate_from_heat_and_text(self):
        video = dict(platform="TikTok", kind="video", video_version="v1", duration_s=9, id="v",
                     url="https://example.invalid/v", frames_available=True, author="a",
                     request="r", published_at=END, ready=False, reason="no_text")
        ev = dict(platform="TikTok", type="visual", id="v", evidence_id="visual1", video_version="v1",
                  start_s=1, end_s=8, action="clip slips", outcome="dropped", continuity="uncut",
                  reviewed=True, reviewer="synthetic")
        write_jsonl(self.snap / "visual.jsonl", [video])
        self.p.update(evidence=[ev], H1=claim("visual1"))
        self.assertEqual(self.export()["confirmed_needs"], 1)
        self.assertEqual(read_csv(self.out / "needs.csv")[0]["quoted_evidence"], "0")
        with self.assertRaises(ValueError):
            evaluate_problem({"TikTok": dict(evidence=[ev])}, datetime.fromisoformat(END))
        ledger = dict(mode="rescreen", problems=[dict(self.p, forms=[], in_report=False,
                      decision="pending", origin="historical_rescreen")])
        metric, _ = review_problems(ledger, [video], [], None, 0, [])
        self.assertEqual(metric["visual_nomination_ids"], ["desk"])
        self.assertEqual(metric["candidate_new_ids"], [])
        ev["end_s"] = 10
        self.assertEqual(self.export()["confirmed_needs"], 0)

    def test_no_inferred_or_unread_evidence(self):
        self.p["evidence"] = [dict(type="inference", evidence_id="e0")]
        self.assertEqual(self.export()["confirmed_needs"], 0)
        self.p["evidence"] = fixture()["evidence"]
        log = self.d / "reads.jsonl"
        write_jsonl(log, [])
        self.assertEqual(self.export(args=["--reads", str(log)])["high_value_forms"], 0)

    def test_archive_request_names_and_zero(self):
        write_jsonl(self.d / "requests.jsonl", [dict(name="r", phase="fixed",
                     meta=dict(charged_micro=0, call_id="call1"))])
        write_jsonl(self.d / "samples.jsonl", [dict(self.rows[0], phase="fixed", request="r")])
        requests = build_requests(self.d)
        rows, missing = adapt_samples(self.d, requests, {}, {})
        self.assertEqual((requests[0]["charged_micro"], missing, rows[0]["phase"]), (0, [], "fixed"))
        self.assertEqual(form_classification(dict(form="车外挂载支架")), "unspecified")

    def test_summary_only_does_not_verify_a_market(self):
        reviews = self.f["demand_validation"]["checks"]["amazon_reviews"]
        reviews["records"] = [dict(source_ref="amazon_reviews", note="customers report failures")]
        s = self.export()
        self.assertEqual((s["queries_complete"], s["market_checked"], s["high_value_forms"]), (1, 0, 0))

    def test_success_requires_resolution(self):
        reviews = self.f["demand_validation"]["checks"]["amazon_reviews"]
        reviews["records"].append(dict(reviews["records"][0], review_id="other", stars=5,
                                       outcome="solved", source_ref="success", quote="Works"))
        self.assertEqual(self.export()["high_value_forms"], 0)
        self.f["H2"].update(against=["success"], resolution="only works with thicker board")
        self.assertEqual(self.export()["high_value_forms"], 1)

    def test_intent_for_different_form_and_unsubstantiated_override(self):
        self.p["evidence"][0]["intent_form_id"] = "another"
        self.assertEqual(self.export()["high_value_forms"], 0)
        self.p["evidence"][0]["intent_form_id"] = "f1"
        self.f["initial_status"] = "待验证"
        self.assertEqual(self.export()["high_value_forms"], 0)
        decision = json.loads((self.out / "decisions.jsonl").read_text(encoding="utf8"))
        self.assertEqual(decision["final_status"], "待验证")
        self.f["override"] = dict(reviewer="judge", reason="payment evidence", refs=["e0"])
        self.assertEqual(self.export()["high_value_forms"], 1)

    def test_bad_identity_future_edit_and_title_only(self):
        self.p["evidence"][0].update(author="someone")
        self.p["evidence"][1].update(thread_id="wrong")
        self.rows[2].update(edited_at="2099-01-01T00:00:00Z")
        self.rows[3].update(title=self.rows[3]["text"])
        write_jsonl(self.snap / "ready.jsonl", self.rows)
        s = self.export()
        self.assertEqual(s["high_value_forms"], 0)
        for key in ("wrong_author", "wrong_thread", "edited_after_cutoff", "title_needs_detail"):
            self.assertEqual(s["missing_by_kind"][key], 1)

    def test_actions_and_roles(self):
        for e in self.p["evidence"][:2]:
            e.update(purchase_quote="paid for a clip", purchased_object="clip",
                     result_quote="it slips daily", result="failed")
        self.rows[1]["author"] = "A0"
        write_jsonl(self.snap / "ready.jsonl", self.rows)
        self.p["evidence"][2].update(role="suggestion")
        self.p["evidence"][3].update(same_task=False)
        self.export()
        row = read_csv(self.out / "needs.csv")[0]
        self.assertEqual([row[k] for k in ("firsthand_authors", "actor_authors",
                         "paid_failure_authors", "unresolved_authors", "known_threads")],
                         ["5", "1", "1", "1", "6"])

    def test_targeted_cannot_raise_heat(self):
        self.rows[0]["phase"] = "targeted"
        write_jsonl(self.snap / "ready.jsonl", self.rows)
        heat = dict(as_of=END, problems={"desk": {"Reddit": dict(
            evidence=[dict(id=r["id"], quote=r["text"], kind="post", author=r["author"],
                           thread=r["id"], published_at=END) for r in self.rows])}})
        path = self.d / "heat.json"
        path.write_text(json.dumps(heat), encoding="utf-8")
        s = self.export(args=["--heat-evidence", str(path)])
        self.assertEqual((s["heat_evaluated"], s["high_value_forms"]), (0, 1))
