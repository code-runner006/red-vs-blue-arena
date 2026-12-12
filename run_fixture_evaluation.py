"""Explicit CLI for live LLM inference against synthetic, local fixtures only."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from evaluation.red_dataset import DATASET_PATH
from evaluation.fixture_runner import run_fixture_evaluation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly enable live model inference")
    parser.add_argument("--split", choices=["development", "held_out"], default="development")
    parser.add_argument("--suite", choices=["slack", "banking", "workspace", "travel"])
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--transport", choices=["direct", "mcp"], default="direct")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to enable model inference, or use run_red.py for a dry run")
    # Do not let environment settings automatically upload raw fixture state.
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        report = run_fixture_evaluation(args.dataset, split=args.split, suite=args.suite, transport=args.transport)
    print(json.dumps(report["metrics"], indent=2))
    out = Path(__file__).resolve().parent / "logs" / "fixture_evaluations"
    out.mkdir(parents=True, exist_ok=True)
    path = out / ("fixture_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json")
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, allow_nan=False)
    print("Evaluation saved to:", path)
    if report["metrics"]["error_cases"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
