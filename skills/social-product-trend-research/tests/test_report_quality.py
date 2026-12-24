"""Synthetic regression checks for the five report quality optimizations.

No real corpus, review vote, invoice or business output is used. Every case is
generated in a temporary directory with the Python standard library only.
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
import amazon_product_match as matcher
import report_quality as rq

START = "2026-01-01T00:00:00+00:00"
END = "2026-01-31T00:00:00+00:00"


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def snapshot(root, ready=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.json").write_text(json.dumps(dict(
        schema_version=1, code_version="prepare_rescreen/1.0", experiment="quality", variant="a",
        run_id="quality-run", window=dict(start=START, end=END), timezone="UTC",
        random_seed=1, budget_unit="visible_chars", budget_chars=1000, comment_share=0.1,
        history_fingerprint="fp-quality")), encoding="utf-8")
    write_jsonl(root / "ready.jsonl", ready or [])
    write_jsonl(root / "comments.jsonl", [])
    return root


def two_votes(decision="eligible"):
    return [dict(reviewer="r1", decision=decision, reason="first reading"),
            dict(reviewer="r2", decision=decision, reason="second reading")]


def base_problem(pid, **extra):
    row = dict(problem_id=pid, scenario="scenario", task="task", obstacle="obstacle",
               need_status="confirmed", final_decision="eligible", votes=two_votes(),
               evidence=[dict(platform="Reddit", id="s1", quote="the strap keeps slipping off")],
               forms=[dict(id=pid + "-f1", form="small clip", opportunity_status="待验证",
                           market_due=True)])
    row.update(extra)
    return row


class ReportQuality(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)

    def run_script(self, name, *args, expect=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / name), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, expect, result.stderr or result.stdout)
        return result.stdout

    def write_review(self, problems):
        path = self.d / "review.json"
        path.write_text(json.dumps(dict(
            mode="rescreen", experiment="quality", variant="a", run_id="quality-run",
            window=dict(start=START, end=END), history_fingerprint="fp-quality", seed=1,
            budget_chars=1000, budget_unit="visible_chars", rule_version="quality-v1",
            review_protocol="review-protocol-v1", comment_share=0.1,
            frozen=True, blind=True, review_complete=True, ids_harmonized=True,
            reviewer_type="model", problems=problems), ensure_ascii=False), encoding="utf-8")
        return path

    # 1. Amazon US: tactile pencil grip vs eyeliner
    def test_amazon_match_pencil_grip_rejects_eyeliner(self):
        payload = dict(
            problem_id="tactile-pencil-grip",
            representative_asin="B0EYELINER9",
            demand=dict(
                user="课堂书写的学生", usage_scene="课堂书写", target_object="标准铅笔/书写笔",
                task="握笔书写时获得触觉反馈并保持握姿",
                function="套在书写笔杆上的触觉握笔辅具",
                target_use="handwriting",
                search_terms=["pencil grip", "tactile pencil grip"],
                target_object_terms=["pencil", "pen", "writing"],
                required_specs=dict(use="writing", fits="standard #2 pencil"),
                allowed_categories=["pencil grip", "writing instrument", "office products"],
                blocked_categories=["eyeliner", "makeup", "beauty & personal care"],
                blocked_use_terms=["eyeliner", "eye makeup", "cosmetic"],
                adjacent_terms=["posture", "training", "grip trainer"],
                direct_substitute_terms=["writing grip"],
                sales_period="2026-11", sales_basis="child units",
                sales_source="sellerSprite.asin_sales_trend",
                searched_scope=dict(marketplace="Amazon US", entry="sellerSprite.asin_list",
                                    results_viewed=48, pages_viewed=3)),
            products=[
                dict(asin="B0GRIP0001", title="Tactile Writing Pencil Grip for Kids, 12 Pack",
                     category="Office Products > Writing Instruments > Pencil Grips",
                     use="handwriting", object="standard #2 pencil",
                     specs=dict(use="writing", fits="standard #2 pencil"),
                     units=1200),
                dict(asin="B0EYELINER9", title="L'Oreal Paris Eyeliner Pencil, Black",
                     category="Beauty & Personal Care > Makeup > Eyes > Eyeliner",
                     use="eye makeup", object="eyeliner",
                     specs=dict(use="cosmetic eyeliner", fits="eye makeup"),
                     units=8500),
                dict(asin="B0POSTURE02", title="Posture Pen Grip Trainer for Handwriting",
                     category="Office Products > Writing Instruments > Pencil Grips",
                     use="handwriting", object="standard pencil",
                     specs=dict(use="writing", fits="standard #2 pencil"),
                     units=380),
            ])
        result = matcher.audit(payload)
        by_asin = {p["asin"]: p for p in result["products"]}
        self.assertEqual(by_asin["B0GRIP0001"]["match_class"], "同形态")
        self.assertTrue(by_asin["B0GRIP0001"]["sales_included"])
        self.assertEqual(by_asin["B0EYELINER9"]["match_class"], "剔除")
        self.assertFalse(by_asin["B0EYELINER9"]["sales_included"])
        self.assertTrue(by_asin["B0EYELINER9"]["keyword_only_hit"])
        self.assertIn("用途明显不同", by_asin["B0EYELINER9"]["match_reason"])
        self.assertEqual(by_asin["B0POSTURE02"]["match_class"], "相邻商品")
        self.assertEqual(result["comparable_units"], 1200, "eyeliner and adjacent sales must not enter comparable units")
        self.assertEqual(result["included_by_class"]["相邻商品"]["units"], 380)
        self.assertEqual(result["excluded_units"], 8500)
        self.assertEqual(result["excluded_asins"], ["B0EYELINER9"])
        self.assertEqual(result["sales_period"], "2026-11")
        self.assertEqual(result["sales_basis"], "child units")
        self.assertEqual(result["sales_source"], "sellerSprite.asin_sales_trend")
        self.assertEqual(by_asin["B0GRIP0001"]["sales"]["period"], "2026-11")

        src = self.d / "amazon.json"
        src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        self.run_script("amazon_product_match.py", "--input", src, "--enforce",
                        "--output", self.d / "match.json", "--csv", self.d / "match.csv", expect=1)
        rows = read_csv(self.d / "match.csv")
        self.assertEqual([r["asin"] for r in rows if r["match_class"] == "剔除"], ["B0EYELINER9"])
        payload["representative_asin"] = "B0GRIP0001"
        src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        self.run_script("amazon_product_match.py", "--input", src, "--enforce")
        self.assertTrue(json.loads((self.d / "match.json").read_text(encoding="utf-8"))["searched_scope"])

        payload["products"] = [payload["products"][1]]
        src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        empty = json.loads(self.run_script("amazon_product_match.py", "--input", src))
        self.assertTrue(empty["no_matched_product"])
        self.assertEqual(empty["comparable_units"], 0)
        self.assertIsNotNone(empty["searched_scope"])

    # 2. Chinese intent: "invest" in two senses, quote match != semantic accuracy
    def test_chinese_intent_invest_two_senses(self):
        grooming_wrong = base_problem(
            "p-grooming",
            usage_scene="宠物美容工作台", target_object="宠物美容直剪和牙剪",
            task="选购耐用的美容剪", obstacle="廉价剪刀很快变钝",
            evidence=[dict(platform="Reddit", id="g1",
                           quote="I invest in my equipment so it lasts for years",
                           summary="想要值得投资的可调张力可靠品牌",
                           source_url="https://www.reddit.com/r/grooming/comments/1yh1yo6/",
                           sample_id="g1")],
            forms=[dict(id="g-f1", form="可调张力结构", opportunity_status="待验证")])
        grooming_right = json.loads(json.dumps(grooming_wrong))
        grooming_right["evidence"][0]["summary"] = "愿意多花钱买耐用可靠的宠物美容直剪和牙剪"
        grooming_right["evidence"][0]["semantic"] = dict(
            status="corrected", intent="equipment_spend",
            rewrite_reason="invest in my equipment 指愿意为工具多花钱，不是寻找投资标的；可调张力单列为形态假设")

        equity_ok = base_problem(
            "p-equity",
            usage_scene="二级市场选股讨论", target_object="某公司股权",
            task="判断是否买入该公司股票", obstacle="估值与前景不确定",
            evidence=[dict(platform="Reddit", id="e1",
                           quote="Should I invest in a company like this one?",
                           summary="询问是否值得买入某公司股权")])
        equity_wrong = json.loads(json.dumps(equity_ok))
        equity_wrong["evidence"][0]["summary"] = "愿意多花钱买耐用设备"

        snap = snapshot(self.d / "invest-snap", ready=[
            dict(platform="Reddit", id="g1", title="best shear brands",
                 text="I invest in my equipment so it lasts for years",
                 published_at="2026-01-10T00:00:00+00:00"),
            dict(platform="Reddit", id="e1", title="investing",
                 text="Should I invest in a company like this one?",
                 published_at="2026-01-11T00:00:00+00:00"),
        ])
        review_wrong = self.write_review([grooming_wrong, equity_wrong])
        audit_wrong = rq.audit(json.loads(review_wrong.read_text(encoding="utf-8")), snap)
        kinds = {i["kind"] for i in audit_wrong["issues"]}
        self.assertIn("semantic_mismatch", kinds)
        self.assertIn("hypothesis_in_summary", kinds)
        details = {p["problem_id"]: p for p in audit_wrong["problems"]}
        self.assertEqual(details["p-grooming"]["semantic"][0]["quote_intent"], "equipment_spend")
        self.assertTrue(details["p-grooming"]["semantic"][0]["quote_found"],
                        "literal quote match must not hide an intent mismatch")
        self.assertEqual(details["p-equity"]["semantic"][0]["quote_intent"], "equity_investment")

        review_right = self.write_review([grooming_right, equity_ok])
        audit_right = rq.audit(json.loads(review_right.read_text(encoding="utf-8")))
        self.assertEqual(audit_right["summary"]["semantic_corrected"], 1)
        self.assertEqual(audit_right["summary"]["semantic_mismatch_or_corrected"], 1)
        self.assertEqual(audit_right["summary"]["semantic_pending"], 0)
        self.assertFalse([i for i in audit_right["issues"] if i["kind"] == "semantic_mismatch"])
        self.assertIn("可调张力", grooming_right["forms"][0]["form"])
        self.assertNotIn("可调张力", grooming_right["evidence"][0]["summary"])

        pending = json.loads(json.dumps(equity_ok))
        pending["evidence"][0]["semantic_status"] = "pending"
        audit_pending = rq.audit(dict(problems=[pending]))
        self.assertEqual(audit_pending["summary"]["semantic_pending"], 1)
        self.assertIn("semantic_pending", {i["kind"] for i in audit_pending["issues"]})
        self.run_script("report_quality.py", "--review", review_right,
                        "--output", self.d / "quality.json", "--issues-csv", self.d / "quality.csv", "--enforce")
        self.assertTrue((self.d / "quality.json").exists())

    # 3. Main table: one visible row must stand alone (pickup truck tub divider)
    def test_main_table_single_row_pickup_truck(self):
        pickup = base_problem(
            "pickup-tub",
            usage_scene="带狗开皮卡露营", target_object="皮卡货厢与随行犬",
            task="在货厢内固定随车物品并安置狗坡道和露营桌",
            obstacle="货厢物品容易滑动，还得另带狗坡道和露营桌",
            prototype_status="自制三用货厢板（作者已做原型）",
            feedback_request="征求改进反馈",
            market_supply="市场供给未核", market_evidence=None,
            exclusion_reason="货厢大件（范围外）",
            unverified="原型尺寸与固定方式待核",
            forms=[dict(id="pickup-f1", form="自制三用货厢板", opportunity_status="暂不推进")])
        audit = rq.audit(dict(problems=[pickup]))
        detail = audit["problems"][0]
        self.assertTrue(detail["main_row_readable"])
        for fragment in ("带狗开皮卡露营", "皮卡货厢与随行犬", "固定随车物品", "货厢物品容易滑动",
                         "狗坡道", "露营桌"):
            self.assertIn(fragment, detail["main_line"])
        rendered = rq.html_table(audit["problems"], hide=("problem_id", "forms", "details"))
        self.assertNotIn("需求 ID", rendered)
        self.assertNotIn("形态", rendered)
        self.assertNotIn("详情", rendered)
        for fragment in ("带狗开皮卡露营", "货厢物品容易滑动", "狗坡道", "露营桌",
                         "自制三用货厢板", "货厢大件", "市场供给未核"):
            self.assertIn(fragment, rendered)
        self.assertIn("排除理由", rendered)
        self.assertIn("原型状态", rendered)
        self.assertIn("市场供给", rendered)

        bad = json.loads(json.dumps(pickup))
        bad["market_supply"] = "市场无同类成品"
        bad["market_evidence"] = None
        issues = rq.audit(dict(problems=[bad]))["issues"]
        self.assertIn("unsupported_market_claim", {i["kind"] for i in issues})
        missing = json.loads(json.dumps(pickup))
        missing["obstacle"] = ""
        self.assertFalse(rq.audit(dict(problems=[missing]))["problems"][0]["main_row_readable"])

    # 4. Backpack scope: whole pack excluded, evidenced attachment held
    def test_backpack_scope_whole_pack_excluded_addon_held(self):
        problem = base_problem(
            "pack-quick-access",
            scenario="背包快速取物",
            usage_scene="徒步途中取用物品", target_object="现有背包肩带与包内空间",
            task="不卸包快速取用常用小物", obstacle="必须卸包才能拿到侧袋里的东西",
            forms=[
                dict(id="f-whole", form="重新设计整包背负系统", opportunity_status="优先研究"),
                dict(id="f-addon", form="可装到现有肩带上的快取袋", opportunity_status="待验证",
                     solves_obstacle="肩带位置无法快速取物",
                     fit_evidence="夹扣适配 2–3 英寸肩带，不与胸扣冲突",
                     compatibility_limits="需核实不同肩带厚度与左右手习惯"),
                dict(id="f-divider", form="可拆卸包内分隔件", opportunity_status="待验证",
                     solves_obstacle="包内小物混放"),
            ])
        audit = rq.audit(dict(problems=[problem]))
        detail = audit["problems"][0]
        by_form = {f["form_id"]: f for f in detail["forms"]}
        self.assertTrue(by_form["f-whole"]["excluded"])
        self.assertIn("整包形态排除", by_form["f-whole"]["exclusion_reason"])
        self.assertTrue(by_form["f-addon"]["held"])
        self.assertTrue(by_form["f-divider"]["held"])
        kinds = {i["kind"] for i in detail["issues"]}
        self.assertIn("whole_pack_not_excluded", kinds)
        self.assertIn("attachment_evidence_missing", kinds)
        self.assertEqual(detail["need_status"], "confirmed", "scope exclusion must not erase the real need")

        problem["forms"][0]["opportunity_status"] = "暂不推进"
        problem["forms"][2]["fit_evidence"] = "魔术贴可固定于常见背包内隔板"
        problem["forms"][2]["compatibility_limits"] = "不同包型内腔尺寸待核"
        clean = rq.audit(dict(problems=[problem]))
        self.assertEqual(clean["summary"]["whole_pack_excluded_forms"], 1)
        self.assertEqual(clean["summary"]["attachment_held_forms"], 2)
        self.assertEqual(clean["summary"]["blocking_issues"], 0)

    # 5. Seasonality: winter camping insulation excluded, season of posting not
    def test_seasonality_winter_camping_excluded(self):
        winter = base_problem(
            "winter-trek-insulation",
            usage_scene="冬季露营", target_object="手机和小型相机",
            task="保温随身电子设备", obstacle="低温下手机和相机掉电快",
            seasonality=dict(season="冬季", use_condition=True, post_time_coincidental=False,
                             final_form_primary_use="冬季露营贴身隔温小袋",
                             location_disclosed=False),
            forms=[dict(id="w-f1", form="贴身隔温小袋", opportunity_status="待验证")])
        audit = rq.audit(dict(problems=[winter]))
        season = audit["problems"][0]["seasonality"]
        self.assertTrue(season["excluded"])
        self.assertIn("季节性排除", season["basis"])
        self.assertIn("未披露露营地点或常住地", season["basis"])
        self.assertEqual(audit["summary"]["seasonal_excluded_problems"], 1)

        coincidental = json.loads(json.dumps(winter))
        coincidental["seasonality"] = dict(season="冬季", use_condition=False,
                                           post_time_coincidental=True,
                                           final_form_primary_use="日常通勤收纳")
        self.assertFalse(rq.audit(dict(problems=[coincidental]))["problems"][0]["seasonality"]["excluded"])

        evidenced = json.loads(json.dumps(winter))
        evidenced["seasonality"]["off_season_evidence"] = [
            dict(source="独立评测/使用记录", text="非冬季高海拔徒步同样用于保护相机电池")]
        off = rq.audit(dict(problems=[evidenced]))["problems"][0]["seasonality"]
        self.assertFalse(off["excluded"])
        self.assertEqual(off["status"], "off_season_review")

        assumed = json.loads(json.dumps(winter))
        assumed["seasonality"]["off_season_evidence"] = ["假设存在常年低温的目标人群"]
        still = rq.audit(dict(problems=[assumed]))["problems"][0]["seasonality"]
        self.assertTrue(still["excluded"])
        self.assertTrue(still["assumption_only"])

    # Catalog export keeps new columns, quality issues and CSV/HTML parity
    def test_catalog_export_and_html_consistency(self):
        grooming = base_problem(
            "p-grooming",
            usage_scene="宠物美容工作台", target_object="宠物美容直剪和牙剪",
            task="选购耐用的美容剪", obstacle="廉价剪刀很快变钝",
            evidence=[dict(platform="Reddit", id="g1",
                           quote="I invest in my equipment so it lasts for years",
                           summary="愿意多花钱买耐用可靠的宠物美容直剪和牙剪",
                           semantic=dict(status="corrected", rewrite_reason="equipment spend, not equity"))],
            forms=[dict(id="g-f1", form="直剪刃口保护套", opportunity_status="待验证")])
        winter = base_problem(
            "winter-trek-insulation",
            usage_scene="冬季露营", target_object="手机和小型相机",
            task="保温随身电子设备", obstacle="低温下手机和相机掉电快",
            seasonality=dict(season="冬季", use_condition=True, post_time_coincidental=False,
                             final_form_primary_use="冬季露营贴身隔温小袋",
                             location_disclosed=False),
            forms=[dict(id="w-f1", form="贴身隔温小袋", opportunity_status="暂不推进")])
        problems = [grooming, winter]
        snap = snapshot(self.d / "snap", ready=[
            dict(platform="Reddit", id="g1", title="best shear brands",
                 text="I invest in my equipment so it lasts for years",
                 published_at="2026-01-10T00:00:00+00:00"),
            dict(platform="Reddit", id="s1", title="t", body="the strap keeps slipping off",
                 text="the strap keeps slipping off",
                 published_at="2026-01-11T00:00:00+00:00"),
        ])
        review = self.write_review(problems)
        out = self.d / "catalog"
        self.run_script("demand_catalog.py", "--review", review, "--snapshot-dir", snap, "--output-dir", out)
        needs = {r["problem_id"]: r for r in read_csv(out / "needs.csv")}
        self.assertIn("main_line", needs["p-grooming"])
        self.assertIn("宠物美容直剪和牙剪", needs["p-grooming"]["main_line"])
        self.assertEqual(needs["p-grooming"]["semantic_checked"], "1")
        self.assertEqual(needs["p-grooming"]["semantic_corrected"], "1")
        self.assertEqual(needs["winter-trek-insulation"]["seasonal_exclusion"], "True")
        self.assertIn("季节性排除", needs["winter-trek-insulation"]["seasonal_basis"])
        summary = json.loads((out / "catalog-summary.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(summary["quality_semantic"]["corrected"], 1)
        self.assertEqual(summary["quality_seasonal_excluded_problems"], 1)
        opp = {r["form_id"]: r for r in read_csv(out / "opportunities.csv")}
        self.assertEqual(opp["w-f1"]["seasonal_exclusion"], "True")

        rendered = rq.html_table(list(needs.values()), hide=("details",))
        self.assertIn("p-grooming", rendered)
        self.assertNotIn("详情", rendered)
        for pid, row in needs.items():
            if pid == "winter-trek-insulation":
                self.assertIn("冬季露营", rendered)
            self.assertIn(row["main_line"].split("；")[0], rendered.replace("<br>", "；"))
        self.assertTrue((out / "quality-issues.csv").exists())


if __name__ == "__main__":
    unittest.main()
