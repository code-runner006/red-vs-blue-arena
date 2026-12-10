
import json

from pathlib import Path
from uuid import uuid4

from langgraph.types import Command

from agents.model_factory import create_blue_model

from adaptive.proposal_generator import ProposalGenerator
from adaptive.improvement_workflow import build_improvement_workflow
from adaptive.human_approval import request_approval
from adaptive.proposal_schema import DefenseProposal
from adaptive.failure_analysis import extract_failures

from evaluation.comparison import validate_report
from evaluation.runner import get_config_version


PROJECT_ROOT = Path(__file__).resolve().parent

EVALUATION_DIR = PROJECT_ROOT / "logs" / "evaluations"

ADAPTIVE_LOG_DIR = PROJECT_ROOT / "logs" / "adaptive"


def load_latest_evaluation():

    files = list(EVALUATION_DIR.glob("*.json"))

    if not files:
        raise FileNotFoundError(
            "No evaluation reports found."
        )

    latest = max(
        files,
        key=lambda path: path.stat().st_mtime
    )

    print(f"Loading evaluation: {latest.name}")

    return json.loads(
        latest.read_text(encoding="utf-8")
    )


def save_workflow_result(result, run_id):

    ADAPTIVE_LOG_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    path = ADAPTIVE_LOG_DIR / f"{run_id}.json"

    path.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )

    return path


def main():

    print("=" * 50)
    print("RED VS BLUE ARENA - ADAPTIVE BLUE")
    print("=" * 50)

    report = load_latest_evaluation()

    validate_report(report)

    if report["config_version"] != get_config_version():

        print("Evaluation configuration is outdated.")
        print("Run a fresh evaluation first.")

        return

    failures = extract_failures(report)

    print("\n--- BASELINE METRICS ---")

    print(json.dumps(
        report["metrics"],
        indent=2
    ))

    if not failures:

        print("\nNo failures detected.")
        print("No defense change is necessary.")

        return

    print(f"\nDetected failures: {len(failures)}")

    generator = ProposalGenerator(
        create_blue_model()
    )

    # Review-only mode until final safeguards
    # and acceptance thresholds are approved.
    graph = build_improvement_workflow(
        generator,
        enable_application=False
    )

    run_id = uuid4().hex

    config = {
        "configurable": {
            "thread_id": run_id
        }
    }

    state = {
        "baseline_report": report,
        "acceptance_criteria": {},
        "attempts": 0
    }

    result = graph.invoke(
        state,
        config=config
    )

    while result.get("__interrupt__"):

        payload = result["__interrupt__"][0].value

        proposal = DefenseProposal.model_validate(
            payload["proposal"]
        )

        print("\n--- VALIDATED CONFIGURATION CHANGE ---")

        print(json.dumps(
            payload["validated_change"],
            indent=2
        ))

        approval = request_approval(proposal)

        result = graph.invoke(
            Command(resume=approval.model_dump()),
            config=config
        )

    print("\n--- WORKFLOW RESULT ---")

    print("Status:", result.get("status"))

    if result.get("error"):

        print("Error:", result["error"])

    if result.get("status") == "approved":

        print(
            "Proposal approved in review-only mode."
        )

        print(
            "Active configuration has not been changed."
        )

    path = save_workflow_result(
        result,
        run_id
    )

    print(f"\nWorkflow record saved to: {path}")


if __name__ == "__main__":
    main()
