"""Offline retrieval and live A/B evaluation harness for pronunciation hints.

Uses synthetic fixtures in tests/fixtures/pronunciation_eval.json.
Never touches the user's real SQLite database or prints credentials.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
from queue import Queue
import sys
import tempfile
import time
from unittest.mock import patch

from doubao_input.personal import PersonalStore
from doubao_input.polish import PolishManager, selected_credential
from doubao_input.settings import Settings
from doubao_input.spelling_candidates import candidates

DEFAULT_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/pronunciation_eval.json"
GROUPS = ("name_pos", "name_neg", "han_pos", "han_neg")


def load_fixture(path=DEFAULT_FIXTURE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    vocab = data["vocabulary"]
    cases = data["cases"]
    if not isinstance(vocab, list) or not isinstance(cases, list) or not cases:
        raise ValueError("Invalid pronunciation evaluation fixture")
    seen = set()
    for case in cases:
        cid = case["id"]
        if cid in seen or case["group"] not in GROUPS:
            raise ValueError(f"Invalid case entry: {cid}")
        if not isinstance(case["transcript"], str) or len(case["transcript"]) > 512:
            raise ValueError(f"Invalid transcript length: {cid}")
        seen.add(cid)
    return data


def _vocabulary_map(lines):
    entries = {}
    for line in lines:
        term, _, reading = line.partition("|")
        entries[term.strip()] = reading.strip()
    return entries


def evaluate_offline(fixture, cases=None):
    """Evaluate local phonetic retrieval recall and literal-guard precision offline."""
    vocab = _vocabulary_map(fixture["vocabulary"])
    selected = cases if cases is not None else fixture["cases"]
    t0 = time.monotonic()
    hits = {}
    expected_total = expected_pass = 0
    empty_total = empty_pass = 0
    failures = []
    for case in selected:
        found = candidates(case["transcript"], vocab, ())
        found_words = [word for _, word in found]
        hits[case["id"]] = found
        if "expect_local" in case:
            expected_total += 1
            if all(word in found_words for word in case["expect_local"]):
                expected_pass += 1
            else:
                failures.append({
                    "id": case["id"], "kind": "missing_local",
                    "expected": case["expect_local"], "actual": found, "note": case["note"],
                })
        if case.get("expect_local_empty"):
            empty_total += 1
            if not found:
                empty_pass += 1
            else:
                failures.append({
                    "id": case["id"], "kind": "unexpected_local",
                    "expected": [], "actual": found, "note": case["note"],
                })
    elapsed_ms = round((time.monotonic() - t0) * 1000, 2)
    return {
        "mode": "offline",
        "cases": len(selected),
        "expected_local_pass": expected_pass,
        "expected_local_total": expected_total,
        "empty_local_pass": empty_pass,
        "empty_local_total": empty_total,
        "elapsed_ms": elapsed_ms,
        "failures": failures,
        "hits": hits,
    }


def _percentile(values, pct):
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * pct / 100) - 1)
    return ordered[index]


def check_output(case, result):
    if result is None:
        return False
    return (all(token in result for token in case["must_contain"])
            and all(token not in result for token in case["must_not_contain"]))


def score_runs(runs):
    """Aggregate one or more live evaluation runs into a structured summary."""
    all_rows = [row for run in runs for row in run]
    per_group = {}
    for gname in GROUPS:
        rows = [r for r in all_rows if r["group"] == gname]
        if not rows:
            continue
        passed = sum(r["ok"] for r in rows)
        per_group[gname] = {
            "pass": passed,
            "total": len(rows),
            "rate": round(passed / len(rows), 4),
        }
    neg_rows = [r for r in all_rows if r["group"].endswith("_neg")]
    pos_rows = [r for r in all_rows if r["group"].endswith("_pos")]
    delays = [r["ms"] for r in all_rows]
    failures = [r for r in all_rows if not r["ok"]]
    timeouts = sum(r["result"] is None for r in all_rows)
    return {
        "runs": len(runs),
        "total_pass": sum(r["ok"] for r in all_rows),
        "total_cases": len(all_rows),
        "overall_rate": round(sum(r["ok"] for r in all_rows) / len(all_rows), 4) if all_rows else 0.0,
        "pos_pass": sum(r["ok"] for r in pos_rows),
        "pos_total": len(pos_rows),
        "false_positives": sum(r["result"] is not None and not r["ok"] for r in neg_rows),
        "neg_total": len(neg_rows),
        "timeouts": timeouts,
        "p50_ms": _percentile(delays, 50),
        "p95_ms": _percentile(delays, 95),
        "groups": per_group,
        "failures": failures,
    }


def compare_reports(baseline, current):
    """Compare two live evaluation reports (e.g. before vs after a change)."""
    def fail_ids(report):
        return {f["id"] for f in report.get("failures", ())}

    before_fails = fail_ids(baseline)
    after_fails = fail_ids(current)
    return {
        "overall_delta": round(current["overall_rate"] - baseline["overall_rate"], 4),
        "false_positive_delta": current["false_positives"] - baseline["false_positives"],
        "p50_delta_ms": current["p50_ms"] - baseline["p50_ms"],
        "p95_delta_ms": current["p95_ms"] - baseline["p95_ms"],
        "fixed": sorted(before_fails - after_fails),
        "regressed": sorted(after_fails - before_fails),
    }


def _run_live_case(case, settings, api_key):
    started = time.monotonic()
    queue = Queue()
    manager = PolishManager(queue.put)
    box = []
    try:
        manager.start(case["transcript"], settings, api_key, lambda res, msg: box.append((res, msg)))
        queue.get(timeout=7)()
    except Exception as exc:
        box.append((None, f"error: {exc}"))
    finally:
        manager.close()
    ms = int((time.monotonic() - started) * 1000)
    result, err = box[0] if box else (None, "timeout")
    return {
        "id": case["id"],
        "group": case["group"],
        "ok": check_output(case, result),
        "ms": ms,
        "result": result,
        "error": err,
        "note": case["note"],
    }


def evaluate_live(fixture, cases=None, *, runs=1, workers=4):
    settings = Settings.load()
    api_key = selected_credential(settings)
    if not api_key:
        raise RuntimeError("No polishing credential available in local Settings/ApiKeyStore")
    selected = cases if cases is not None else fixture["cases"]
    vocab_text = "\n".join(fixture["vocabulary"])
    all_runs = []
    with tempfile.TemporaryDirectory() as tmp:
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            PersonalStore().save_words(vocab_text)
            for _ in range(runs):
                rows = []
                with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                    futures = [pool.submit(_run_live_case, case, settings, api_key) for case in selected]
                    for fut in as_completed(futures):
                        rows.append(fut.result())
                rows.sort(key=lambda row: row["id"])
                all_runs.append(rows)
    summary = score_runs(all_runs)
    summary["mode"] = "live"
    summary["model"] = settings.polish_model
    summary["provider"] = settings.polish_provider
    summary["reasoning_enabled"] = bool(settings.polish_reasoning_enabled)
    return summary


def _filter_cases(cases, groups, prefixes):
    result = cases
    if groups:
        allowed = set(groups)
        result = [c for c in result if c["group"] in allowed]
    if prefixes:
        result = [c for c in result if any(c["id"].startswith(p) for p in prefixes)]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE), help="Path to JSON benchmark fixture")
    parser.add_argument("--live", action="store_true", help="Run live polishing against configured model")
    parser.add_argument("--runs", type=int, default=1, help="Number of live runs for stability measurement")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent requests in --live mode")
    parser.add_argument("--group", action="append", choices=GROUPS, help="Filter by case group")
    parser.add_argument("--id", action="append", help="Filter by case ID prefix")
    parser.add_argument("--json-out", help="Write structured JSON report to this path")
    parser.add_argument("--compare", help="Compare live report against a previous JSON report")
    args = parser.parse_args(argv)

    fixture = load_fixture(args.fixture)
    selected = _filter_cases(fixture["cases"], args.group, args.id)
    if not selected:
        sys.exit("No matching cases.")

    offline = evaluate_offline(fixture, selected)
    print(
        f"[offline] cases={offline['cases']} "
        f"local_recall={offline['expected_local_pass']}/{offline['expected_local_total']} "
        f"literal_guards={offline['empty_local_pass']}/{offline['empty_local_total']} "
        f"elapsed={offline['elapsed_ms']}ms"
    )
    for item in offline["failures"]:
        print(f"  OFFLINE FAIL {item['id']} ({item['kind']}): expected={item['expected']} actual={item['actual']}")

    report = offline
    if args.live:
        live = evaluate_live(fixture, selected, runs=args.runs, workers=args.workers)
        live["offline"] = {k: v for k, v in offline.items() if k != "hits"}
        report = live
        print(
            f"[live] model={live['model']} runs={live['runs']} "
            f"total={live['total_pass']}/{live['total_cases']} ({live['overall_rate']:.1%}) "
            f"false_positives={live['false_positives']}/{live['neg_total']} "
            f"timeouts={live['timeouts']} "
            f"P50={live['p50_ms']}ms P95={live['p95_ms']}ms"
        )
        for gname in GROUPS:
            if gname in live["groups"]:
                g = live["groups"][gname]
                print(f"  {gname:10s}: {g['pass']}/{g['total']} ({g['rate']:.1%})")
        for fail in live["failures"]:
            print(f"  FAIL {fail['id']} ({fail['note']}): {fail['result']!r} (err={fail['error']!r})")
        if args.compare:
            baseline = json.loads(Path(args.compare).read_text(encoding="utf-8"))
            diff = compare_reports(baseline, live)
            report["comparison"] = diff
            print(f"[compare] {json.dumps(diff, ensure_ascii=False)}")

    if args.json_out:
        serializable = {k: v for k, v in report.items() if k != "hits"}
        Path(args.json_out).write_text(json.dumps(serializable, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if not args.live and offline["failures"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
