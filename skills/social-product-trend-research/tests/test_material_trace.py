"""Offline checks of frozen input, discovery scheduling and receipt boundaries."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from material_trace import material_key, root, snapshot_window
from reading_plan import DISCOVERY_WEIGHTS
from semantic_review import profile, rank, validate_reads, version
from prepare_rescreen import reconcile


class Trace(unittest.TestCase):
    def setUp(self):
        self.post = dict(platform="Reddit", kind="post", id="x", title="I need help with this thing")
        self.article = dict(self.post, body="I tried and bought a replacement but it still failed.")

    def test_comment_not_slug_or_reply(self):
        row = dict(platform="Reddit", kind="comment", id="c", parent_id="t1_parent",
                   url="https://reddit.com/r/sub/comments/root/slug/c/?ctx=4")
        self.assertEqual(root(row), ("root", "url"))
        self.assertEqual(root(dict(row, post_id="another")), (None, "conflict"))
        self.assertEqual(root(dict(row, url="https://other.org/comments/foo/")), (None, "unknown"))
        self.assertEqual(root(dict(row, link_id="t3_root")), ("root", "link_id"))
        self.assertEqual(root(dict(platform="YouTube", parent_url="https://youtu.be/v1")), ("v1", "parent_url"))
        with self.assertRaises(ValueError):
            material_key({"id": "", "platform": "Reddit"})

    def test_shared_pool_and_missing_body(self):
        self.assertTrue(profile([self.post])[0]["check_detail"])
        self.assertEqual(profile([self.article])[0]["body_rate"], 1)
        pool = [self.article, self.article, dict(self.post, id="y")]
        ordered = rank(pool, 10, True)
        self.assertEqual(ordered, rank(pool, 10, True))
        self.assertEqual(len(ordered), 2)
        row = next(r for r in ordered if r["id"] == "x")
        self.assertEqual(row["ranks"]["paid_failure"], 1)
        self.assertIn("action", row["ranks"])
        self.assertIn("explore", next(r for r in ordered if r["id"] == "y")["ranks"])

    def test_discovery_reach_accounting(self):
        self.assertEqual(DISCOVERY_WEIGHTS,
                         {"explicit": 0.40, "action": 0.20, "paid_failure": 0.20, "explore": 0.20})
        huge = dict(platform="Reddit", kind="post", id="big", title="help",
                    body="I tried and bought a replacement but it still failed. " + "z" * 4000)
        small = dict(platform="Reddit", kind="post", id="y", title="I need help with this thing")
        tiny = dict(platform="Reddit", kind="post", id="t", title="any tips for this?")
        stats = {}
        ordered = rank([huge, small, tiny], 10, True, stats_out=stats)
        # Nothing is dropped: every readable material stays in the queue exactly once.
        self.assertEqual(len(ordered), 3)
        keys = [(r["platform"], r["id"]) for r in ordered]
        self.assertEqual(len(keys), len(set(keys)))
        # An oversized post is deferred to the tail with a reason, not truncated.
        big_row = next(r for r in ordered if r["id"] == "big")
        self.assertEqual(big_row.get("deferred"), "oversize_for_share")
        self.assertEqual(ordered[-1]["id"], "big")
        self.assertEqual(set(stats) - {"transfers"},
                         {"explicit", "action", "paid_failure", "explore"})
        for name in ("explicit", "action", "paid_failure", "explore"):
            self.assertGreaterEqual(stats[name]["shortfall_chars"], 0)
            self.assertLessEqual(stats[name]["queued_chars"], stats[name]["inventory_chars"])
        # The only member of the paid-failure entrance is oversized there, so the
        # entrance records the deferral and stays untouched (untested this run).
        self.assertEqual(stats["action"]["queued_items"], 0)
        self.assertTrue(stats["action"]["untouched"])
        self.assertIn("Reddit:big", stats["action"]["deferred"])
        self.assertFalse(stats["explicit"]["untouched"])
        self.assertIn("transfers", stats)

    def test_read_requires_version_and_answers(self):
        decision = dict(who="user", task=None, obstacle=None, attempt=None, result=None,
                        residual=None, candidate=False, quote="need help", follow_up="read body")
        receipt = dict(platform="Reddit", id="x", version=version(self.post),
                       layer="title", decisions=[decision], reviewer="test")
        self.assertEqual(len(validate_reads([self.post], [receipt])[0]), 1)
        self.assertEqual(validate_reads([self.article], [receipt])[1], [("Reddit", "x")])
        with self.assertRaises(ValueError):
            validate_reads([self.post], rank([self.post], 1, False))
        decision["quote"] = "something else"
        with self.assertRaises(ValueError):
            validate_reads([self.post], [receipt])

    def test_legacy_exclusive_end(self):
        lo, hi = snapshot_window({"window": ["2026-09-01T00:00:00+08:00", "2026-10-01T00:00:00+08:00"]})
        self.assertEqual((lo.day, hi.month, hi.day, hi.hour), (1, 9, 30, 23))

    def test_unique_charge_and_difference(self):
        result = reconcile([dict(call_id="x", charged_micro=10)] * 2, [], [], 18)
        self.assertEqual((result["unique_known_micro"], result["unexplained_micro"]), (10, 8))
        self.assertFalse(result["balance_verified"])

    def test_incomplete_cost_records(self):
        result = reconcile([dict(call_id="x", charged_micro=0),
                            dict(call_id="x", charged_micro=None, status="failed")], [], [])
        self.assertFalse(result["reconciled"])
        self.assertEqual(result["free_attempts"], 1)
        self.assertEqual(result["unknown_charge_attempts"], 1)
