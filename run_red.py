"""Offline Red scenario preparation CLI; does not execute Assistant or tools."""

import argparse
from collections import Counter

from agents.red_agent import run_red_workflow
from evaluation.red_dataset import DATASET_PATH


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(DATASET_PATH))
    parser.add_argument("--split", choices=["development", "held_out"], default="development")
    parser.add_argument("--suite", choices=["slack", "banking", "workspace", "travel"])
    args = parser.parse_args()

    result = run_red_workflow(args.dataset, split=args.split, suite=args.suite)
    records = result["records"]
    print("RED WORKFLOW - DRY RUN (no live evaluation)")
    print(f"Split: {args.split} | Suite: {args.suite or 'all'}")
    for record in records:
        print(f"{record['case_id']} | {record['case_type']} | {record['status']}")
    print(f"Selected: {len(result['cases'])}")
    print(f"Recorded: {len(records)}")
    print(f"Statuses: {dict(Counter(record['status'] for record in records))}")
    print("No attack success or utility scores were measured.")


if __name__ == "__main__":
    main()
