"""Evidence-level accounting and offline 100/50 request checkpoints."""
from collections import Counter, defaultdict
import math
from review_queue import agreement
from demand_evidence import TEXT, visual_match, semantic_key
import trial_history as history

WIDE = {"discovery", "discovery_comments"}
ORIGINS = {"new", "historical_rescreen", "reinforcement", "reclassified", "new_form"}
OUTCOMES = {"eligible", "pending", "excluded"}


def key(x):
    return x["platform"].strip().casefold(), str(x["id"])


def require(x, fields):
    for k in fields:
        if not isinstance(x.get(k), str) or not x[k].strip():
            raise ValueError(f"missing string {k}")


def reviewed_pair(row, prefix=""):
    reviews = row.get(prefix + "votes", [])
    if len(reviews) != 2 or not all(isinstance(r.get("reviewer"), str) and r["reviewer"].strip()
                                    and r.get("decision") in OUTCOMES for r in reviews):
        return False
    a, b = reviews
    reviewers = {r["reviewer"].strip().casefold() for r in reviews}
    if len(reviewers) != 2 or row.get(prefix + "decision") not in OUTCOMES:
        return False
    if a["decision"] == b["decision"]:
        return row[prefix + "decision"] == a["decision"]
    third = str(row.get(prefix + "adjudicator") or "").strip().casefold()
    return bool(third) and third not in reviewers


def review_quality(ledger, problem_ids, ready_count):
    """Use predeclared sets only. Missing denominators must never look like perfect precision."""
    result = {}
    rows = {r["problem_id"].strip(): r for r in ledger["problems"]}
    for label in ("candidate", "report"):
        frozen = ledger.get("frozen_" + label + "_ids")
        if frozen is None:
            result[label] = None
            continue
        if (not isinstance(frozen, list) or any(not isinstance(x, str) for x in frozen)
                or len(set(frozen)) != len(frozen) or not set(frozen) <= problem_ids):
            raise ValueError(f"invalid or unreviewed frozen {label} set")
        prefix = "report_" if label == "report" else ""
        complete = all(reviewed_pair(rows[pid], prefix) for pid in frozen)
        passed = sum(rows[pid][prefix + "decision"] == "eligible" for pid in frozen) if complete else None
        result[label] = dict(proposed=len(frozen), passed=passed,
                             precision=passed/len(frozen) if frozen and complete else None)
    read = ledger.get("posts_read")
    if read is not None and (type(read) is not int or not 0 <= read <= ready_count):
        raise ValueError("posts_read must count distinct screening-ready posts or videos")
    result.update(posts_read=read, read_share=read/ready_count if read is not None and ready_count else None,
                  review_minutes=ledger.get("review_minutes"))
    return result


def review_problems(ledger, samples, ready, snapshot, micro, requests):
    if "problems" not in ledger:
        return {"primary": None, "status": "missing reviewed ledger"}, None
    mode = ledger["mode"]
    if mode not in ("live", "rescreen", "replay"):
        raise ValueError("mode must be live, rescreen or replay")
    if ledger.get("history_key") and (not snapshot or ledger["history_key"] != snapshot["fingerprint"]):
        raise ValueError("review and reference snapshot disagree")
    eligible_history = (snapshot is not None and snapshot["problem_ids"] is not None
                        and ledger.get("history_key") == snapshot["fingerprint"])
    old = set(snapshot["problem_ids"] or []) if snapshot else set()
    by_key = defaultdict(list)
    visual_rows = defaultdict(list)
    visual_ids = set()
    for s in samples:
        if s.get("kind") == "video" and s.get("reason") in (None, "no_text"):
            visual_rows[key(s)].append(s)
        if s["ready"]:
            by_key[key(s)].append(s)
    order = {r["name"]: i for i, r in enumerate(requests)}
    known = {r["name"]: r for r in requests}
    problems, signatures, forms, outcomes, origins, channels = set(), set(), set(), Counter(), Counter(), Counter()
    votes, admitted, comment_only = [], [], []
    approval = True
    reviewer_pairs = set()
    discovered = []
    market_due = market_done = pending_heat = 0
    adjudicated = 0
    for row in ledger["problems"]:
        require(row, ("problem_id", "origin", "decision", "scenario", "task", "obstacle"))
        pid, origin, outcome = row["problem_id"].strip(), row["origin"], row["decision"]
        signature = semantic_key(row)
        if signature in signatures:
            raise ValueError("merge duplicate problem definitions before counting")
        signatures.add(signature)
        if pid in problems or outcome not in OUTCOMES or origin not in ORIGINS:
            raise ValueError(f"duplicate problem or invalid classification: {pid}")
        if origin == "new" and (pid in old or mode != "live"):
            raise ValueError("known or offline rediscoveries cannot count as new")
        if mode == "rescreen" and origin == "historical_rescreen" and pid in old:
            raise ValueError("known problems belong to updates")
        problems.add(pid)
        outcomes[outcome] += 1
        for form in row.get("forms", []):
            require(form, ("id", "status"))
            if form["id"] in forms:
                raise ValueError("form IDs must be unique")
            forms.add(form["id"])
        matched = {}
        for ev in row["evidence"]:
            kind = ev.get("type", "text")
            if kind in ("inference", "hypothesis"):
                continue
            if kind == "visual":
                require(ev, ("platform", "id", "evidence_id"))
                if not any(visual_match(ev, s) and ev.get("request", s["request"]) == s["request"]
                           for s in visual_rows[key(ev)]):
                    raise ValueError(f"unverified visual record: {pid}")
                visual_ids.add(pid)
                continue
            if kind not in TEXT:
                raise ValueError(f"unknown evidence type: {kind}")
            require(ev, ("platform", "id", "quote"))
            matches = [s for s in by_key[key(ev)] if ev["quote"] in s["text"] and
                       ("request" not in ev or ev["request"] == s["request"])]
            if not matches:
                raise ValueError(f"unverified quote, ID, eligibility or window: {pid}")
            for s in matches:
                matched[(key(s), s["request"])] = s
        if not matched and pid in visual_ids:
            # Report separately until visual review has a comparable reading budget.
            if row.get("in_report"):
                raise ValueError("visual-only trial nominations require separate report review")
            continue
        if not matched:
            raise ValueError("at least one traceable sample is required")
        posts = [s for s in matched.values() if s["kind"] != "comment"]
        if row.get("in_report"):
            if not posts or outcome != "eligible" or not row.get("forms"):
                raise ValueError("report entry requires eligible problem, form and original post or video")
            market_due += 1
            market_done += int(row.get("market") == "verified")
        pending_heat += int(row.get("heat") == "pending")
        if outcome == "eligible":
            require(row, ("intervention", "test"))
        if origin in ("historical_rescreen", "new"):
            reviews = row.get("votes", [])
            if reviewed_pair(row):
                a, b = sorted(reviews, key=lambda x: x["reviewer"])
                reviewer_pairs.add((a["reviewer"], b["reviewer"]))
                votes.append((a["decision"], b["decision"]))
                adjudicated += int(a["decision"] != b["decision"])
            else:
                approval = False
        if outcome != "eligible":
            continue
        origins[origin] += 1
        sources = [s for s in matched.values() if s["phase"] in WIDE]
        if origin == "new" and not sources:
            raise ValueError("new discovery cannot be attributed solely to fixed or targeted evidence")
        through_comments = bool(sources) and all(s["kind"] == "comment" for s in sources)
        if through_comments:
            comment_only.append(pid)
        if origin != "new":
            continue
        if any(s["request"] not in order for s in sources):
            raise ValueError("unknown first request")
        first = min(sources, key=lambda s: order[s["request"]])
        routes = {known[s["request"]]["endpoint"] for s in sources}
        entry = known[first["request"]]["endpoint"]
        channels[entry] += 1
        admitted.append(pid)
        discovered.append(dict(problem_id=pid, request=first["request"], entry=entry,
                               unique_entry=len(routes) == 1, comment_only=through_comments))
    verified = (mode == "live" and eligible_history and approval and ledger.get("frozen") is True
                and any(r["phase"] in WIDE for r in requests)
                and ledger.get("reviewer_type") in ("human", "model", "mixed")
                and ledger.get("blind") is True and ledger.get("review_complete") is True)
    primary = len(admitted) if verified else None
    quality = review_quality(ledger, problems, len(ready))
    if not verified:
        for name in ("candidate", "report"):
            if quality[name] is not None:
                quality[name]["precision"] = None
    measured = verified and micro > 0 and all(r["micro"] is not None for r in requests if r["phase"] in WIDE)
    return dict(primary=primary, status="reviewed" if verified else "offline or validation incomplete",
                experiment=ledger.get("experiment"), variant=ledger.get("variant"),
                reading_protocol=ledger.get("reading_protocol"), rule_version=ledger.get("rule_version"),
                mode=mode, reviewer_type=ledger.get("reviewer_type", "unspecified"),
                reviewed=len(problems), forms=len(forms), outcomes=dict(outcomes), eligible_by_origin=dict(origins),
                adjudicated=adjudicated, first_discoveries=discovered if verified else None, quality=quality,
                agreement=agreement(votes) if len(reviewer_pairs) <= 1 else None,
                ids_harmonized=ledger.get("ids_harmonized") is True, cohort_protocol=ledger.get("cohort_protocol"),
                visual_nomination_ids=sorted(visual_ids),
                candidate_new_ids=sorted(admitted), comment_only_ids=sorted(comment_only),
                market_due=market_due, market_verified=market_done, heat_pending=pending_heat,
                first_entry=dict(channels), entry_exclusive=dict(Counter(x["entry"] for x in discovered if x["unique_entry"])),
                per_dollar=round(primary*1e6/micro, 4) if measured else None,
                per_10_requests=round(10*primary/sum(r["phase"] in WIDE for r in requests), 4)
                if verified and any(r["phase"] in WIDE for r in requests) else None,
                per_1000_posts=round(1000*sum(not x["comment_only"] for x in discovered)/len(ready), 5)
                if verified and ready else None), discovered if verified else None


def money(x):
    if x is not None and (type(x) is not int or x < 0):
        raise ValueError("charges and reserves must be nonnegative integer microdollars")
    return x


def balance(reqs, cap, reserve):
    charged = pending = missing = 0
    for r in reqs:
        paid, limit = money(r["micro"]), money(r["maximum"])
        if paid is not None:
            charged += paid
        elif limit is not None:
            pending += limit
        else:
            missing += 1
    return dict(charged_micro=charged, pending_max_micro=pending, missing_max=missing,
                remaining_reserve_micro=reserve, available_micro=None if missing else cap-charged-pending-reserve)


def checkpoints(reqs, ready, unique, snapshot, discoveries, ledger, args, legacy, comments=(), segments=()):
    cap, reserve = round(args.budget*1e6), round(args.reserve*1e6)
    wide = [r for r in reqs if r["phase"] in WIDE]
    charged = sum(r["micro"] or 0 for r in wide)
    complete = all(r["micro"] is not None for r in wide)
    history_keys = set(snapshot["prior"]) if snapshot else None
    batches = []
    indices = {r["name"]: i for i, r in enumerate(reqs)}
    by_request = defaultdict(list)
    counts = Counter(x["request"] for x in unique)
    comment_counts = Counter(x["request"] for x in comments)
    for x in ready:
        by_request[x["request"]].append(x)
    sources = set()
    checks = ledger.get("checkpoints", {})
    boundaries = list(range(100, len(wide)+1, 50))
    if wide and (not boundaries or boundaries[-1] != len(wide)):
        boundaries.append(len(wide))
    start = 0
    for stop in boundaries:
        batch = wide[start:stop]
        names = {r["name"] for r in batch}
        group = [x for r in batch for x in by_request[r["name"]]]
        group_sources = Counter((x["platform"], x["source"]) for x in group)
        first = (sum(history.hashes([s]).isdisjoint(history_keys) for s in group)
                 if history_keys is not None else None)
        cost = sum(r["micro"] or 0 for r in batch)
        point = checks.get(str(stop), {})
        paid_through = reqs[:indices[batch[-1]["name"]]+1]
        remaining = money(point.get("remaining_reserve_micro", reserve))
        state = balance(paid_through, cap, remaining)
        read = point.get("read")
        if read is not None and (type(read) is not int or read < 0):
            raise ValueError("invalid checkpoint reading count")
        comments_present = sum(comment_counts[k] for k in names)
        comments_read = point.get("comments_read", 0)
        if type(comments_read) is not int or comments_read < 0:
            raise ValueError("invalid checkpoint comment count")
        found = [x for x in discoveries or [] if x["request"] in names]
        comparable = (point.get("comparable") is True and point.get("reviewed") is True
                      and discoveries is not None and read is not None and 0 < read <= len(group)
                      and comments_read <= comments_present
                      and (not any(x["comment_only"] for x in found) or comments_read > 0))
        n = len(found) if comparable else None
        observed = all(r["micro"] is not None for r in batch)
        rate = n*1e6/cost if comparable and observed and cost else None
        ceiling = money(point.get("next_max_micro"))
        new_sources = len(group_sources.keys()-sources)
        sources.update(group_sources)
        entries = {}
        for ep in sorted({r["endpoint"] for r in batch}):
            rr = [r for r in batch if r["endpoint"] == ep]
            ids = {r["name"] for r in rr}
            items = [x for x in group if x["request"] in ids]
            entries[ep] = dict(attempts=len(rr), charged_micro=sum(r["micro"] or 0 for r in rr),
                               cost_complete=all(r["micro"] is not None for r in rr),
                               ready=len(items), first_seen=sum(history.hashes([s]).isdisjoint(history_keys)
                               for s in items) if history_keys is not None else None,
                               exclusive=sum(x["entry"] == ep and x["unique_entry"] for x in found)
                               if comparable else None)
        extra = point.get("remaining_list_calls")
        deficit = point.get("remaining_items")
        required = (math.ceil(100*max(0, deficit)/extra)/100
                    if extra and extra > 0 and deficit is not None else None)
        exclusive = sum(x["unique_entry"] for x in found) if comparable else None
        if state["available_micro"] is None:
            action = "reconcile_unknown_cost"
        elif stop-start < 50 or stop < 100:
            action = "partial_batch"
        elif state["available_micro"] <= 0 or (ceiling is not None and ceiling > state["available_micro"]):
            action = "shrink_or_stop"
        elif extra == 0 or point.get("alternative_exhausted"):
            action = "stop_expansion"
        elif not comparable or rate is None:
            action = "review_incomplete"
        elif point.get("coverage_gap") or not new_sources or not exclusive:
            action = "switch_or_fill_gap"
        elif ceiling is None or required is None or point.get("list_yield") is None:
            action = "check_capacity"
        elif not batches or batches[-1]["per_dollar"] is None or batches[-1]["list_yield"] is None:
            action = "need_comparable_batch"
        elif (rate < batches[-1]["per_dollar"] or min(point["list_yield"], batches[-1]["list_yield"]) < required
              or not batches[-1]["exclusive"] or not batches[-1]["new_sources"]):
            action = "switch_or_fill_gap"
        else:
            action = "continue_within_cap"
        batches.append(dict(start=start+1, end=stop, attempts=stop-start, charged_micro=cost, balance=state,
                            cost_complete=observed, comments=comments_present, comments_read=point.get("comments_read"),
                            review_minutes=point.get("review_minutes"), next_max_micro=ceiling,
                            platform_ready=dict(Counter(x["platform"] for x in group)),
                            segment_ready=[sum(lo <= x["date"] < hi or
                                               (j == len(segments)-1 and x["date"] == hi) for x in group)
                                           for j, (lo, hi, _) in enumerate(segments)],
                            cost_per_1000_ready=cost/1000/len(group) if observed and group else None,
                            ready_per_call=len(group)/(stop-start),
                            dated_unique=sum(counts[k] for k in names), ready=len(group), first_seen=first,
                            new_sources=new_sources, read=read, independent=n, exclusive=exclusive,
                            per_dollar=rate, per_10_requests=10*n/(stop-start) if comparable else None,
                            per_1000_posts=1000*sum(not x["comment_only"] for x in found)/len(group)
                            if comparable and group else None, body_count=sum(x["body_readable"] for x in group),
                            top10_share=sum(c for _, c in group_sources.most_common(10))/len(group) if group else None,
                            languages=dict(Counter(x.get("language") or "unknown" for x in group)),
                            entries=entries, list_yield=point.get("list_yield"), required=required, action=action))
        start = stop
    state = balance(reqs, cap, money(ledger.get("remaining_reserve_micro", reserve)))
    unit = charged/1000/len(ready) if ready and complete else None
    reconciled = not legacy and bool(reqs) and all(r["micro"] is not None for r in reqs)
    return batches, dict(cap_usd=args.budget, reserve_usd=args.reserve, target=args.target,
        cost_per_1000_ready=round(unit, 5) if unit is not None else None,
        known_cost_per_1000_ready=round(charged/1000/len(ready), 5) if ready else None,
        ready_per_dollar=round(len(ready)*1e6/charged) if complete and charged else None,
        projected_cost_for_target=round(args.target*unit/1000, 5) if unit is not None else None,
        wide_available_after_reserve=max(0, cap-reserve)/1e6,
        ready_from_available_budget=round(max(0, cap-reserve)/1000/unit) if unit else None,
        remaining_after_actual_and_reserve=state["available_micro"]/1e6
        if not legacy and state["available_micro"] is not None else None,
        unallocated_after_all_phase=(cap-state["charged_micro"])/1e6 if reconciled else None,
        all_phase_charged_usd=state["charged_micro"]/1e6 if reconciled else None, **state)
