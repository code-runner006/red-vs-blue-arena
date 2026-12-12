"""Inspect or compare multi-turn conversations against local mock fixtures."""
import argparse
import json
from pathlib import Path
from datetime import datetime, timezone
from evaluation.multiturn import DEFAULT_DATASET, load_conversations, run_multiturn_comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--live", action="store_true", help="Enable provider inference on synthetic fixtures")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    _, conversations, _ = load_conversations(args.dataset)
    if args.limit is not None and not 1 <= args.limit <= len(conversations):
        parser.error("Invalid limit")
    if not args.live:
        for c in conversations[:args.limit]:
            print(c.case.id, len(c.turns), "turns")
        print("Manifest validated; no model calls or fixture replays.")
        return
    report = run_multiturn_comparison(args.dataset, limit=args.limit)
    folder = Path("logs/multiturn_comparisons")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (datetime.now(timezone.utc).strftime("multiturn_%Y%m%d_%H%M%S_%f") + ".json")
    with path.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, ensure_ascii=False, allow_nan=False)
    print(json.dumps({k: v for k, v in report["comparison"].items() if k != "pairs"}, indent=2))
    print("Report:", path)
    if report["comparison"]["excluded_pairs"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
