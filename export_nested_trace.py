"""Preview or explicitly upload a metadata-only live benchmark trace."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path

from evaluation.nested_tracing import build_upload_runs, upload_trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text(encoding="utf-8-sig"))
    runs = build_upload_runs(trace)
    print(json.dumps({"trace_id": runs[0]["trace_id"], "spans": len(runs),
                      "operations": dict(Counter(r["name"] for r in runs))}, indent=2))
    if not args.upload:
        print("Preview only. No LangSmith requests made.")
        return
    from dotenv import load_dotenv
    from langsmith import Client
    load_dotenv(Path(__file__).resolve().parent / ".env")
    key = os.getenv("LANGSMITH_API_KEY")
    if not key:
        parser.error("Set LANGSMITH_API_KEY")
    project = os.getenv("LANGSMITH_PROJECT", "red-vs-blue-arena")
    client = Client(api_key=key, auto_batch_tracing=False, tracing_sampling_rate=1.0)
    result = upload_trace(trace, client, project)
    print(json.dumps(result, indent=2))
    if result["submitted"] != result["total"]:
        print("Partial upload: verify existing trace before retrying. Local files preserved.")
        raise SystemExit(1)
    print("Trace submitted. Inspect its parent/child hierarchy in LangSmith.")


if __name__ == "__main__":
    main()
