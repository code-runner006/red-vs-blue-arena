"""Review a Stage 10 development comparison; optionally benchmark an approved policy in memory."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from adaptive.fixture_improvement import (prepare_review, extract_fixture_failures,
    FixtureProposalGenerator, benchmark_candidate)
from evaluation.red_dataset import DATASET_PATH
from security.config_snapshot import capture_configuration


def save_record(out, name, data):
    out.mkdir(parents=True, exist_ok=True)
    path = out / name
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
    print("Saved:", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Stage 10 comparison JSON")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--live", action="store_true", help="Enable proposal model and interactive review")
    parser.add_argument("--remember", action="store_true", help="Save sanitized incidents even in preview mode")
    parser.add_argument("--benchmark", action="store_true", help="After approval, rerun baseline and candidate locally")
    parser.add_argument("--activate", action="store_true", help="Offer final activation only after successful full development benchmark")
    args = parser.parse_args()
    if args.benchmark and not args.live:
        parser.error("--benchmark requires --live and human approval")
    if args.activate and not (args.live and args.benchmark):
        parser.error("--activate requires --live and --benchmark")
    snapshot = capture_configuration()
    raw = args.dataset.read_bytes()
    source_report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    review = prepare_review(source_report, raw, snapshot)
    if args.activate and (review["suite"] is not None or raw != DATASET_PATH.read_bytes()):
        parser.error("--activate requires an all-suite comparison of the bundled dataset")
    memory = None
    if args.remember or args.live:
        from adaptive.incident_memory import IncidentMemory
        memory = IncidentMemory()
        print("Incident memory:", json.dumps(memory.record_comparison(source_report, raw, snapshot)))
    failures = extract_fixture_failures(review)
    print(json.dumps({"metrics": review["metrics"], "failures": failures}, indent=2))
    if not args.live:
        print("Preview only. No model calls or configuration changes.")
        return
    if not any("execution_or_evaluation_error" not in f["failure_types"] for f in failures):
        print("No scored failures eligible for a policy proposal. Investigate execution errors separately.")
        return
    from adaptive.improvement_workflow import build_improvement_workflow
    from adaptive.human_approval import request_approval, ApprovalDecision
    from adaptive.proposal_schema import DefenseProposal
    from agents.model_factory import create_blue_model, create_assistant_model
    from langgraph.types import Command
    from langsmith import tracing_context
    blue_model = create_blue_model()
    if blue_model.model_name != review["blue_model"]:
        raise ValueError("Blue model differs from reviewed report")
    run_id = uuid4().hex
    graph = build_improvement_workflow(FixtureProposalGenerator(blue_model, snapshot, incident_memory=memory), enable_application=False)
    config = {"configurable": {"thread_id": run_id}}
    out = Path(__file__).resolve().parent / "logs" / "fixture_adaptive"
    with tracing_context(enabled=False):
        result = graph.invoke({"baseline_report": review, "acceptance_criteria": {}, "attempts": 0}, config=config)
        while result.get("__interrupt__"):
            payload = result["__interrupt__"][0].value
            print(json.dumps(payload["validated_change"], indent=2))
            approval = request_approval(DefenseProposal.model_validate(payload["proposal"]))
            result = graph.invoke(Command(resume=approval.model_dump()), config=config)
        result["configuration_applied"] = False
        save_record(out, run_id + "_review.json", result)
        print("Review status:", result.get("status"), "— active configuration unchanged")
        if result.get("error") and result.get("status") == "generation_failed":
            print("Proposal generation error type:", result["error"])
        if args.benchmark and result.get("status") == "approved":
            if capture_configuration().version != snapshot.version:
                raise ValueError("Active configuration changed during review; rerun comparison")
            if args.dataset.read_bytes() != raw:
                raise ValueError("Dataset changed during review")
            report = benchmark_candidate(review, raw, snapshot,
                DefenseProposal.model_validate(result["proposal"]), ApprovalDecision.model_validate(result["approval"]),
                create_assistant_model(), blue_model)
            save_record(out, run_id + "_benchmark.json", report)
            print(json.dumps(report["comparison"], indent=2))
            if args.activate:
                from adaptive.persistent_defense import validate_candidate, approve_candidate, FinalApproval
                proposal = DefenseProposal.model_validate(result["proposal"])
                first = ApprovalDecision.model_validate(result["approval"])
                gate = validate_candidate(review, raw, snapshot, proposal, first, report)
                print("Final activation gate:", json.dumps(gate, indent=2))
                if not gate["accepted"]:
                    print("Candidate rejected; active policy unchanged.")
                    return
                print("Candidate change:", proposal.proposed_change.model_dump_json(indent=2))
                if input("Permanently activate this exact validated policy? (y/N): ").strip().lower() != "y":
                    print("Final approval declined; active policy unchanged.")
                    return
                reviewer = input("Local reviewer name: ").strip()
                final = FinalApproval(activation_id=gate["activation_id"], approved=True, reviewer=reviewer)
                active = approve_candidate(review, raw, snapshot, proposal, first, report, final)
                print("Active policy version:", active.version)
    if result.get("status") not in {"approved", "no_failures"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
