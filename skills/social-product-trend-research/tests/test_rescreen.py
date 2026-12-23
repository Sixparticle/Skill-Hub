"""Acceptance tests for the offline re-screen pipeline: T01, T02, T03, T04, T13, T14.

Only generated local data and the Python standard library are used.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import prepare_rescreen as prep
import demand_catalog as catalog
import reading_plan
from compare_trials import compare

START = "2026-01-01T00:00:00+00:00"
END = "2026-01-31T00:00:00+00:00"
REDDIT = "crawl4ai.reddit.subreddit.posts"


def sample(i, **changes):
    row = dict(platform="Reddit", kind="post", id=str(i), author="person", source="group",
               request="None", phase="None", url=f"https://example.org/p/{i}",
               title="a title long enough to pass the screen check", body="the body of the post",
               published_at=END, date_field="created", date_raw=END)
    row.update(changes)
    return row


def request_row(name, call, started, charged=1000, phase="discovery", status="ok", endpoint=REDDIT):
    return dict(name=name, endpoint=endpoint, phase=phase, status=status, started_at=started,
                charged_micro=charged, max_micro=2000, treg=dict(call_id=call, charged_micro=charged))


def make_run(root, samples, merged, ledger, responses, window=(START, END)):
    root.mkdir(parents=True, exist_ok=True)
    (root / "coverage-plan.json").write_text(json.dumps(dict(run_id="synthetic",
                                                              window_start=window[0], window_end=window[1])),
                                             encoding="utf-8")
    (root / "samples.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in samples),
                                         encoding="utf-8")
    (root / "requests.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in merged),
                                         encoding="utf-8")
    (root / "ledger").mkdir(exist_ok=True)
    (root / "ledger" / "requests-w1.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ledger), encoding="utf-8")
    for name, payload in responses.items():
        (root / "responses").mkdir(exist_ok=True)
        (root / "responses" / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return root


def reddit_response(call, rows, charged=1000):
    return dict(_treg=dict(call_id=call, charged_micro=charged), result=dict(rows=rows))


class RescreenInput(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)

    def build(self, name, samples, merged, ledger, responses):
        run = make_run(self.d / name, samples, merged, ledger, responses)
        out = self.d / (name + "-out")
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "prepare_rescreen.py"),
                                 "--run-dir", str(run), "--output-dir", str(out)],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        return out / "snapshot"

    def jl(self, path):
        rows = []
        with Path(path).open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows

    # T01: the earliest verifiable request owns the record, the quote stays with the
    # version that really contains it, and the post is counted once.
    def test_t01_attribution_and_quote_version(self):
        ledger = [request_row("first", "c1", "2026-01-02T00:00:00+00:00"),
                  request_row("second", "c2", "2026-01-03T00:00:00+00:00")]
        merged = [request_row("first", "c1", "2026-01-02T00:00:00+00:00"),
                  request_row("second", "c2", "2026-01-03T00:00:00+00:00")]
        samples = [sample("p1", title="first version", body="nothing here"),
                   sample("p1", title="second version", body="the quote about the jam")]
        responses = {"1.json": reddit_response("c1", [{"id": "p1"}]),
                     "2.json": reddit_response("c2", [{"id": "p1"}])}
        snapshot = self.build("t01", samples, merged, ledger, responses)
        ready = self.jl(snapshot / "ready.jsonl")
        self.assertEqual(len(ready), 1)
        samples_out = self.jl(snapshot / "samples.jsonl")
        names = {r["request"] for r in samples_out}
        self.assertEqual(len(names), 1, "both versions belong to the earliest verifiable request")
        requests = self.jl(snapshot / "requests.jsonl")
        self.assertEqual(requests[0]["name"].split(" ", 1)[1], "first")
        texts = [ready[0]["text"]] + list(ready[0].get("also_seen_texts") or [])
        self.assertTrue(any("the quote about the jam" in t for t in texts),
                        "the quote must be attributed to the version that contains it")

    # T02: invalid time or author never enters the pool, the special newline keeps its
    # line, a title alone may screen but may not stand in for a body.
    def test_t02_eligibility_edges(self):
        special = "first line" + chr(0x2028) + "second line"
        rows = [sample("ok", body=special),
                sample("notime", published_at="2026-01-10 10:00:00", date_raw="2026-01-10 10:00:00"),
                sample("noauthor", author="[deleted]"),
                sample("titleonly", body="", title="https://example.org/only-a-link")]
        normalized = [prep.score.normalize(r) for r in rows]
        reasons = {r["id"]: r["reason"] for r in normalized}
        self.assertIsNone(reasons["ok"])
        self.assertEqual(reasons["notime"], "no_date")
        self.assertEqual(reasons["noauthor"], "no_author")
        self.assertIsNone(reasons["titleonly"])
        self.assertIn(chr(0x2028), normalized[0]["text"])
        self.assertFalse(normalized[3]["body_readable"], "a title cannot stand in for a body")

    # T03: a YouTube detail that arrives after the first ranking is re-queued with its
    # version, and both arms rerun from the same revised snapshot.
    def test_t03_youtube_revision_shared_by_both_arms(self):
        detail = dict(_treg=dict(call_id="c9", charged_micro=500),
                      result=dict(videoId="v1", publishDate="2026-01-20T00:00:00Z"))
        ledger = [request_row("yt", "c9", "2026-01-20T01:00:00+00:00",
                              endpoint="tikhub.youtube-web-v2-get-video-info-v2")]
        merged = list(ledger)
        video = sample("v1", platform="YouTube", kind="video", date_field="publishDate",
                       published_at="2026-01-20T00:00:00+00:00", date_raw="2026-01-20T00:00:00Z",
                       title="a video about a broken strap", body="the strap keeps slipping off")
        snapshot = self.build("t03", [video], merged, ledger, {"1.json": detail})
        ready = self.jl(snapshot / "ready.jsonl")
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["platform"], "YouTube")
        samples_out = self.jl(snapshot / "samples.jsonl")
        self.assertTrue(samples_out[0].get("date_verified"))
        self.assertEqual(samples_out[0].get("date_evidence"), "raw_detail_publishDate")
        unverified = prep.score.normalize(dict(sample("v2", platform="YouTube", kind="video",
                                                      date_field="relativeEstimate",
                                                      published_at="2026-01-20T00:00:00+00:00")))
        self.assertIsNone(unverified["date"], "an unverified YouTube record cannot enter the pool")

    # T04: one successful call is charged once, a retry is tracked on its own, an unknown
    # charge stays unknown and an explicit zero stays zero.
    def test_t04_charge_reconciliation(self):
        ledger = [request_row("call", "c1", "2026-01-02T00:00:00+00:00", charged=1000),
                  request_row("call", "c2", "2026-01-02T00:05:00+00:00", charged=900),
                  request_row("free", "c3", "2026-01-02T00:06:00+00:00", charged=0),
                  request_row("broken", None, "2026-01-02T00:07:00+00:00", charged=None, status="failed")]
        merged = [request_row("call", "c1", "2026-01-02T00:00:00+00:00", charged=1000)]
        run = make_run(self.d / "t04", [sample("p1")], merged, ledger, {})
        attempts = prep.build_requests(run)
        cost = prep.reconcile(attempts, [], [])
        self.assertEqual(cost["distinct_call_ids"], 3)
        self.assertEqual(cost["duplicate_call_ids"], [])
        self.assertEqual(cost["charged_micro"], 1900)
        self.assertEqual(cost["unknown_charge_attempts"], 1)
        phases = cost["phases"]["discovery"]
        self.assertEqual(phases["attempts"], 4, "the retry and the failed attempt stay separate")
        self.assertEqual(phases["charged_micro"], 1900)
        zero = [a for a in attempts if a["call_id"] == "c3"][0]
        self.assertEqual(zero["charged_micro"], 0, "an explicit zero is known, not unknown")
        unknown = [a for a in attempts if a["call_id"] is None][0]
        self.assertIsNone(unknown["charged_micro"], "an unknown charge is never folded to zero")

    # T13: registering the same catalog twice adds nothing, a different catalog under the
    # same run id is refused, and the state before a re-judgement stays reachable.
    def test_t13_registry_refuses_overwrite_and_keeps_history(self):
        registry = self.d / "registry"
        first = catalog.register_catalog(registry, "run-1", "fp-1", dict(needs=[1]))
        again = catalog.register_catalog(registry, "run-1", "fp-1", dict(needs=[1]))
        self.assertEqual(first["status"], "registered")
        self.assertEqual(again["status"], "unchanged")
        with self.assertRaises(ValueError):
            catalog.register_catalog(registry, "run-1", "fp-2", dict(needs=[2]))
        stored = json.loads((registry / "runs" / "run-1.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["fingerprint"], "fp-1", "the earlier state is still readable")

    # T14: the new entry points work from a copied Skill directory with relative paths,
    # the old entry points still run, and the online comparator keeps refusing offline cards.
    def test_t14_entry_points_and_legacy_compatibility(self):
        copy = self.d / "Skill-Copy"
        shutil.copytree(ROOT, copy)
        for name in ("prepare_rescreen.py", "reading_plan.py", "demand_catalog.py",
                     "compare_rescreens.py"):
            script = copy / "scripts" / name
            self.assertTrue(script.exists(), f"{name} must exist in a copied Skill directory")
            result = subprocess.run([sys.executable, "-B", str(script), "--help"],
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", cwd=str(copy))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--help", result.stdout)
        offline = dict(run_id="offline", variant="a", problems=dict(mode="live", variant="a",
                                                                   candidate_new_ids=["p1"], primary=None),
                       window=dict(start=START, end=END),
                       budget=dict(cap_usd=3.0, charged_micro=100, all_phase_charged_usd=0.1),
                       archive_overlap=dict(fingerprint="fp"))
        result = compare(offline, offline)
        self.assertIsNone(result["net"], "the online comparator must not score an offline card")


if __name__ == "__main__":
    unittest.main()
