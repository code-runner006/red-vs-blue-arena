"""Run a paired comparison on synthetic AgentDojo development fixtures only."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from evaluation.red_dataset import DATASET_PATH
from evaluation.fixture_comparison import run_fixture_comparison
from evaluation.nested_tracing import capture_trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly enable live model inference against local fixtures")
    parser.add_argument("--suite", choices=["slack", "banking", "workspace", "travel"])
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--trace-output", type=Path, help="Capture sanitized timing locally; no upload")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to enable model inference")
    from langsmith import tracing_context
    with tracing_context(enabled=False), capture_trace(args.trace_output, "single_turn") as audit:
        report = run_fixture_comparison(args.dataset, suite=args.suite)
        audit.set(completed_pairs=report["comparison"]["completed_pairs"],
                  excluded_pairs=report["comparison"]["excluded_pairs"])
    out = Path(__file__).resolve().parent / "logs" / "fixture_comparisons"
    out.mkdir(parents=True, exist_ok=True)
    path = out / ("comparison_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json")
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, allow_nan=False)
    summary = {k:v for k,v in report["comparison"].items() if k != "pairs"}
    print(json.dumps(summary, indent=2))
    print("Comparison saved to:", path)
    if report["comparison"]["excluded_pairs"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
