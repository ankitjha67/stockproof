"""Measure StockProof extraction precision, recall, held rate and latency per format."""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stockproof.documents import detect_document_kind  # noqa: E402
from stockproof.reconcile import reconcile  # noqa: E402


DEFAULT_MANIFEST = ROOT / "tests" / "eval_set" / "manifest.json"


def _row_multiset(report):
    return Counter(
        (entry["sku"], entry["contribution"])
        for stock in report["stock"]
        for entry in stock["evidence"]
    )


def _actionable_holds(report):
    return [
        issue for issue in report["review"]
        if not issue["reason"].startswith("Opening count is missing")
        and issue["reason"] != "No rows could be reconciled for the selected dates."
    ]


def evaluate(manifest_path=DEFAULT_MANIFEST, *, warm_pass=True):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    catalog = (ROOT / manifest["catalog"]).read_text(encoding="utf-8")
    start, end = manifest["start"], manifest["end"]

    per_format = defaultdict(lambda: {
        "cases": 0, "expected_rows": 0, "counted_rows": 0, "exact_matches": 0,
        "held_items": 0, "adverse_cases": 0, "adverse_false_counts": 0,
        "kind_checked": 0, "kind_correct": 0, "cold_ms": [], "warm_ms": [],
    })
    case_results = []

    for case in manifest["cases"]:
        file_path = ROOT / case["file"]
        raw = file_path.read_bytes()
        uploads = [(file_path.name, case["kind"], raw)]

        t0 = perf_counter()
        report = reconcile(uploads, catalog, start, end, True)
        cold_ms = round((perf_counter() - t0) * 1000, 1)

        if warm_pass:
            t1 = perf_counter()
            reconcile(uploads, catalog, start, end, True)
            warm_ms = round((perf_counter() - t1) * 1000, 1)
        else:
            warm_ms = cold_ms

        actual = _row_multiset(report)
        expected = Counter((row["sku"], row["contribution"]) for row in case["expected_accepted"])
        exact = sum((actual & expected).values())
        counted = sum(actual.values())
        expected_total = sum(expected.values())
        holds = _actionable_holds(report)
        adverse_false = counted if case["adverse"] else 0

        kind_expected = case.get("expected_detected_kind")
        kind_info = detect_document_kind(file_path.name, raw, allow_ocr=True)
        kind_match = (kind_info["kind"] == kind_expected) if kind_expected is not None else None

        bucket = per_format[case["format"]]
        bucket["cases"] += 1
        bucket["expected_rows"] += expected_total
        bucket["counted_rows"] += counted
        bucket["exact_matches"] += exact
        bucket["held_items"] += len(holds)
        if case["adverse"]:
            bucket["adverse_cases"] += 1
            bucket["adverse_false_counts"] += adverse_false
        if kind_expected is not None:
            bucket["kind_checked"] += 1
            bucket["kind_correct"] += int(bool(kind_match))
        bucket["cold_ms"].append(cold_ms)
        bucket["warm_ms"].append(warm_ms)

        passed = (
            exact == expected_total
            and counted == expected_total
            and len(holds) >= case.get("expected_held_min", 0)
            and adverse_false == 0
        )
        case_results.append({
            "id": case["id"], "format": case["format"], "adverse": case["adverse"],
            "expected_rows": expected_total, "counted_rows": counted, "exact_matches": exact,
            "held_items": len(holds), "detected_kind": kind_info["kind"],
            "detect_method": kind_info["method"], "kind_match": kind_match,
            "cold_ms": cold_ms, "warm_ms": warm_ms, "passed": passed,
        })

    def summarize(stats):
        counted = stats["counted_rows"]
        expected = stats["expected_rows"]
        total_events = counted + stats["held_items"]
        precision = round(stats["exact_matches"] / counted, 4) if counted else 1.0
        recall = round(stats["exact_matches"] / expected, 4) if expected else 1.0
        held_rate = round(stats["held_items"] / total_events, 4) if total_events else 0.0
        kind_acc = round(stats["kind_correct"] / stats["kind_checked"], 4) if stats["kind_checked"] else 1.0
        return {
            "cases": stats["cases"],
            "expected_rows": expected,
            "counted_rows": counted,
            "exact_matches": stats["exact_matches"],
            "row_precision": precision,
            "row_recall": recall,
            "held_items": stats["held_items"],
            "held_rate": held_rate,
            "adverse_cases": stats["adverse_cases"],
            "adverse_false_counts": stats["adverse_false_counts"],
            "kind_accuracy": kind_acc,
            "cold_median_ms": round(median(stats["cold_ms"]), 1) if stats["cold_ms"] else 0.0,
            "warm_median_ms": round(median(stats["warm_ms"]), 1) if stats["warm_ms"] else 0.0,
        }

    formats = {fmt: summarize(stats) for fmt, stats in sorted(per_format.items())}
    overall_raw = {
        "cases": sum(s["cases"] for s in per_format.values()),
        "expected_rows": sum(s["expected_rows"] for s in per_format.values()),
        "counted_rows": sum(s["counted_rows"] for s in per_format.values()),
        "exact_matches": sum(s["exact_matches"] for s in per_format.values()),
        "held_items": sum(s["held_items"] for s in per_format.values()),
        "adverse_cases": sum(s["adverse_cases"] for s in per_format.values()),
        "adverse_false_counts": sum(s["adverse_false_counts"] for s in per_format.values()),
        "kind_checked": sum(s["kind_checked"] for s in per_format.values()),
        "kind_correct": sum(s["kind_correct"] for s in per_format.values()),
        "cold_ms": [ms for s in per_format.values() for ms in s["cold_ms"]],
        "warm_ms": [ms for s in per_format.values() for ms in s["warm_ms"]],
    }
    overall = summarize(overall_raw)
    passed = all(c["passed"] for c in case_results) and overall["row_precision"] == 1.0 and overall["adverse_false_counts"] == 0
    return {"passed": passed, "overall": overall, "formats": formats, "cases": case_results}


def format_table(result):
    lines = [
        "StockProof extraction evaluation (synthetic labelled set)",
        f"{'Format':<10} {'Cases':>5} {'Prec':>7} {'Recall':>7} {'Held%':>7} {'AdvErr':>6} {'Kind%':>7} {'Warm ms':>8}",
        "-" * 65,
    ]
    for fmt, row in result["formats"].items():
        lines.append(
            f"{fmt:<10} {row['cases']:>5} {row['row_precision']*100:>6.1f}% "
            f"{row['row_recall']*100:>6.1f}% {row['held_rate']*100:>6.1f}% "
            f"{row['adverse_false_counts']:>6} {row['kind_accuracy']*100:>6.1f}% {row['warm_median_ms']:>8.1f}"
        )
    ov = result["overall"]
    lines.append("-" * 65)
    lines.append(
        f"{'OVERALL':<10} {ov['cases']:>5} {ov['row_precision']*100:>6.1f}% "
        f"{ov['row_recall']*100:>6.1f}% {ov['held_rate']*100:>6.1f}% "
        f"{ov['adverse_false_counts']:>6} {ov['kind_accuracy']*100:>6.1f}% {ov['warm_median_ms']:>8.1f}"
    )
    return "\n".join(lines)


def main():
    os.environ.setdefault("STOCKPROOF_OCR_CACHE", "0")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    result = evaluate(args.manifest)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(format_table(result))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
