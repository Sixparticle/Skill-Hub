#!/usr/bin/env python3
"""Evaluate product directions using manually verified current and panel evidence."""

import argparse
from datetime import date
from fractions import Fraction
import json
from pathlib import Path
from statistics import median


def read_week(record):
    if record is None:
        return None

    authors = record["authors"]
    items = record["items"]
    top20 = record.get("top20")
    if type(items) is not int or items < 1:
        raise ValueError("items must be a positive integer for a comparable week")
    if type(authors) is not int or not 0 <= authors <= items:
        raise ValueError("authors must be an integer between zero and items")
    if top20 is not None and type(top20) is not bool:
        raise ValueError("top20 must be true, false, or null")
    return {"authors": authors, "density": Fraction(100 * authors, items), "top20": top20}


def evaluate_platform(windows):
    if len(windows) != 5:
        raise ValueError("Each platform needs five weekly slots, including null for missing weeks")

    current, *history = map(read_week, windows)
    previous = history[0]
    result = {
        "current_density": None if current is None else float(current["density"]),
        "median_density": None,
        "median_authors": None,
        "author_change": None,
        "rising": None,
        "sustained": None,
        "new_appearance": False,
    }
    if current is None:
        return result

    if previous is not None and current["top20"] is not None and previous["top20"] is not None:
        result["sustained"] = (
            current["top20"] and previous["top20"]
            and current["authors"] > 0 and previous["authors"] > 0
        )

    if all(week is not None for week in history):
        baseline_density = median(week["density"] for week in history)
        baseline_authors = median(week["authors"] for week in history)
        author_change = current["authors"] - baseline_authors
        result["median_density"] = float(baseline_density)
        result["median_authors"] = baseline_authors
        result["author_change"] = author_change
        if baseline_density == 0:
            result["new_appearance"] = current["authors"] > 0
        else:
            result["rising"] = current["density"] >= 2 * baseline_density and author_change >= 3
    return result


def text_keys(values, field):
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.strip() for value in values
    ):
        raise ValueError(f"{field} must contain nonempty strings")
    return {value.strip() for value in values}


def evaluate_direction(sample):
    posts = sample["posts"]
    if not isinstance(posts, list):
        raise ValueError("posts must be a list of verified original posts")

    authors = text_keys([post["author"] for post in posts], "post authors")
    days = {date.fromisoformat(post["date"]) for post in posts}
    evidence = text_keys(sample["evidence_authors"], "evidence_authors")
    base_passed = len(authors) >= 3 and len(days) >= 2 and len(evidence) >= 2
    platform_results = {
        name: evaluate_platform(windows) for name, windows in sample.get("platforms", {}).items()
    }

    labels = []
    if base_passed and any(row["rising"] for row in platform_results.values()):
        labels.append("正在升温")
    if base_passed and any(row["sustained"] for row in platform_results.values()):
        labels.append("持续热门")
    if not labels:
        new_appearance = any(row["new_appearance"] for row in platform_results.values())
        labels.append("新出现" if new_appearance else "待观察")

    return {
        "base_passed": base_passed,
        "independent_post_authors": len(authors),
        "post_days": len(days),
        "specific_evidence_authors": len(evidence),
        "labels": labels,
        "platforms": platform_results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON object keyed by product form")
    args = parser.parse_args()
    try:
        inputs = json.loads(args.input.read_text(encoding="utf-8-sig"))
        if not isinstance(inputs, dict):
            raise ValueError("Input must be an object keyed by product form")
        results = {}
        for name, sample in inputs.items():
            try:
                results[name] = evaluate_direction(sample)
            except (AttributeError, KeyError, TypeError, ValueError) as error:
                raise ValueError(f"{name}: {error}") from error
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"{error}\n")

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

