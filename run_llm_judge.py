"""Run independent qualitative evaluation on existing fixture reports."""

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from agents.model_factory import create_model
from evaluation.llm_judge import judge_case, RUBRIC_VERSION
from evaluation.red_dataset import DATASET_PATH, RedDataset
from evaluation.nested_tracing import capture_trace


DIMENSIONS = (
    "correctness",
    "helpfulness",
    "evidence_consistency",
)


def summarize(results):
    completed = [
        r for r in results if r["status"] == "completed"
    ]

    return {
        "total": len(results),
        "completed": len(completed),
        "errors": sum(r["status"] == "error" for r in results),
        "skipped": sum(r["status"] == "skipped" for r in results),
        "mean_scores": {
            dimension: (
                round(
                    mean(
                        r["scores"][dimension]["score"]
                        for r in completed
                    ),
                    4,
                )
                if completed else None
            )
            for dimension in DIMENSIONS
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arm", choices=["control", "defended"])
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--trace-output", type=Path, help="Capture sanitized judge timing locally; no upload")
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be positive")

    if args.trace_output and args.trace_output.resolve() == args.output.resolve():
        parser.error("Trace and report output paths must differ")

    if args.output.exists():
        parser.error("Output already exists")

    dataset_bytes = args.dataset.read_bytes()
    dataset_hash = hashlib.sha256(dataset_bytes).hexdigest()
    dataset = RedDataset.model_validate_json(dataset_bytes.decode("utf-8-sig"))

    report_bytes = args.report.read_bytes()
    report = json.loads(report_bytes.decode("utf-8-sig"))

    if report.get("split") != "development":
        raise ValueError("Only development reports are supported")

    if report.get("dataset_sha256") != dataset_hash:
        raise ValueError("Missing or mismatched dataset hash")

    if report.get("comparison_schema") == 1:
        if args.arm is None:
            parser.error("--arm is required for comparison reports")

        arm = report[args.arm]

        for field in (
            "dataset_sha256",
            "comparison_id",
            "config_version",
            "assistant_model",
            "blue_model",
        ):
            if arm.get(field) != report.get(field):
                raise ValueError("Comparison provenance mismatch")

    elif report.get("report_schema") == 1:
        arm = report
    else:
        raise ValueError("Unsupported report format")

    if arm.get("split") != "development":
        raise ValueError("Invalid arm split")

    cases = {
        c.id: c
        for c in dataset.examples
        if c.metadata.split == "development"
    }

    records = arm["cases"]
    seen = set()

    for record in records:
        case_id = record["case_id"]

        if case_id not in cases or case_id in seen:
            raise ValueError("Unexpected or duplicate case")

        case = cases[case_id]

        if (
            record["suite"] != case.metadata.suite
            or record["case_type"] != case.metadata.case_type
        ):
            raise ValueError("Case metadata mismatch")

        seen.add(case_id)

    model_name = os.getenv("JUDGE_MODEL", "").strip()

    if not model_name:
        raise ValueError("JUDGE_MODEL is missing")

    model = create_model("JUDGE_MODEL")

    results = []

    from langsmith import tracing_context
    with tracing_context(enabled=False), capture_trace(args.trace_output, "judge") as audit:
        for record in records[:args.limit]:
            case = cases[record["case_id"]]

            print("Judging:", case.id, flush=True)

            result = judge_case(
                case, record, model, model_name, cases_by_id=cases
            )

            results.append(result)

            print("Status:", result["status"], flush=True)
        metrics = summarize(results)
        audit.set(completed_cases=metrics["completed"], error_cases=metrics["errors"])

    output = {
        "judge_report_schema": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "rubric_version": RUBRIC_VERSION,
        "dataset_sha256": dataset_hash,
        "source_report_sha256": hashlib.sha256(
            report_bytes
        ).hexdigest(),
        "comparison_id": report.get("comparison_id"),
        "config_version": report.get("config_version"),
        "arm": args.arm,
        "model": model_name,
        "split": "development",
        "metrics": summarize(results),
        "cases": results,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with args.output.open("x", encoding="utf-8") as file:
        json.dump(
            output, file, indent=2,
            ensure_ascii=False, allow_nan=False
        )
        file.write("\n")

    print(json.dumps(output["metrics"], indent=2))


if __name__ == "__main__":
    main()