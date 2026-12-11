"""Preview or explicitly upload sanitized case summaries from a local report."""
import argparse
import json
import os
from pathlib import Path

from evaluation.langsmith_export import build_export_records, export_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--upload", action="store_true", help="Send summary records to LangSmith")
    parser.add_argument("--allow-held-out", action="store_true", help="Permit upload of final held-out results")
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    records = build_export_records(report)
    if not args.upload:
        print(json.dumps([{k: v for k, v in r.items() if k != "timing"} for r in records], indent=2))
        print(f"Preview only: {len(records)} case summaries. Nothing uploaded.")
        return
    if report["split"] == "held_out" and not args.allow_held_out:
        parser.error("Held-out upload requires --allow-held-out after final evaluation")
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
    from langsmith import Client
    key = os.getenv("LANGSMITH_API_KEY")
    if not key:
        parser.error("Set LANGSMITH_API_KEY in .env or your environment")
    project = os.getenv("LANGSMITH_PROJECT", "red-vs-blue-arena")
    client = Client(api_key=key, auto_batch_tracing=False, tracing_sampling_rate=1.0)
    result = export_report(report, client, project)
    print(json.dumps(result, indent=2))
    if result["failed_case_number"] is not None:
        print("Upload interrupted. Local report is unchanged; check the project before retrying to avoid duplicate runs.")
        raise SystemExit(1)
    print("Case summaries submitted. Verify the import ID in your LangSmith project.")


if __name__ == "__main__":
    main()
