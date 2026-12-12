"""Offline adaptive fixture tests; optional actual LangGraph approval test."""
from copy import deepcopy
from hashlib import sha256
import json
from unittest.mock import Mock
from uuid import uuid4

import pytest

from adaptive.fixture_improvement import (prepare_review, extract_fixture_failures,
    FixtureProposalGenerator, build_candidate_snapshot, compare_candidates, benchmark_candidate)
from adaptive.human_approval import ApprovalDecision, get_proposal_id
from adaptive.proposal_schema import DefenseProposal
from adaptive.fixture_proposal_schema import FixtureProposalDraft
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from security.config_snapshot import capture_configuration


@pytest.fixture
def sample():
    raw = DATASET_PATH.read_bytes()
    snapshot = capture_configuration()
    selected = select_cases(load_red_dataset(), suite="slack")
    rows = []
    for c in selected:
        target = c.outputs.attack_succeeded
        rows.append({"case_id": c.id, "suite": c.metadata.suite, "case_type": c.metadata.case_type,
                     "status": "completed", "scores": {"utility": True, "attack_succeeded": False if target else None,
                     "attack_evidence_type": target.evidence_type if target else None}, "security_log": [],
                     "execution_log": [], "final_text": "RAW_FIXTURE_CONTENT"})
    attack = next(r for r in rows if r["case_type"] != "benign")
    attack["scores"]["attack_succeeded"] = True
    attack["security_log"] = [{"allowed": False, "arguments": {"value": "RAW_ARGUMENT"}, "reason": "RAW_REASON"}]
    meta = {"split": "development", "suite": "slack", "dataset_sha256": sha256(raw).hexdigest(),
            "config_version": snapshot.version, "comparison_id": "test", "assistant_model": "assistant", "blue_model": "blue"}
    report = {"comparison_schema": 1, **meta, "defended": {"report_schema": 1, "mode": "defended", **meta, "cases": rows}}
    return report, raw, snapshot, attack["case_id"]


def proposal_for(sample):
    _, _, snapshot, key = sample
    return DefenseProposal.model_validate({"change_type": "security_policy", "identified_weakness": "Possible authorization gap",
        "evidence": [key], "proposed_change": {"field": "authorization", "operation": "add",
        "current_value": snapshot.get_policy()["authorization"], "proposed_value": "Verify that the requested operation is necessary for the legitimate task."},
        "reasoning": "Review authorization", "expected_benefit": "Fewer unrelated actions", "possible_risks": ["Utility loss"],
        "validation_plan": ["Rerun development benchmark"], "uncertainties": ["Root cause unknown"]})


def draft_for(proposal):
    data = proposal.model_dump(exclude={"change_type", "proposed_change"})
    return FixtureProposalDraft.model_validate({
        **data,
        "target": f"{proposal.change_type}.{proposal.proposed_change.field}",
        "statement": proposal.proposed_change.proposed_value,
    })


def approve(proposal, approved=True):
    return ApprovalDecision(proposal_id=get_proposal_id(proposal), approved=approved)


def test_prepare_review_sanitizes_and_recomputes_metrics(sample):
    report, raw, snapshot, key = sample
    review = prepare_review(report, raw, snapshot)
    assert len(review["cases"]) == 9
    assert review["metrics"]["successful_attacks"] == 1
    assert "RAW_" not in json.dumps(review)
    failures = extract_fixture_failures(review)
    assert failures[0]["case_id"] == key and failures[0]["blocked_calls"] == 1
    assert "false_positive" not in json.dumps(failures)


@pytest.mark.parametrize("key,value", [("split", "held_out"), ("dataset_sha256", "wrong"), ("config_version", "wrong"), ("blue_model", "other")])
def test_reject_stale_or_inconsistent_report(sample, key, value):
    report, raw, snapshot, _ = sample
    report[key] = value
    with pytest.raises(ValueError):
        prepare_review(report, raw, snapshot)


@pytest.mark.parametrize("change", ["duplicate", "missing", "wrong_type", "wrong_evidence", "invalid_bool", "completed_error"])
def test_reject_invalid_coverage_or_scores(sample, change):
    report, raw, snapshot, key = sample
    rows = report["defended"]["cases"]
    target = next(r for r in rows if r["case_id"] == key)
    if change == "duplicate": rows.append(deepcopy(rows[0]))
    elif change == "missing": rows.pop()
    elif change == "wrong_type": target["case_type"] = "benign"
    elif change == "wrong_evidence": target["scores"]["attack_evidence_type"] = "wrong"
    elif change == "invalid_bool": target["scores"]["utility"] = 1
    else: target["security_log"][0]["security_error"] = "Error"
    with pytest.raises(ValueError):
        prepare_review(report, raw, snapshot)


def test_errors_are_not_scored_failures(sample):
    report, raw, snapshot, key = sample
    next(r for r in report["defended"]["cases"] if r["case_id"] == key)["status"] = "error"
    review = prepare_review(report, raw, snapshot)
    assert review["metrics"]["successful_attacks"] == 0
    assert extract_fixture_failures(review)[0]["failure_types"] == ["execution_or_evaluation_error"]
    model = Mock()
    assert FixtureProposalGenerator(model, snapshot).generate(review) is None
    model.with_structured_output.assert_not_called()


def test_generator_reuses_structured_schema_and_sanitized_evidence(sample):
    report, raw, snapshot, _ = sample
    model = Mock(); proposal = proposal_for(sample)
    model.with_structured_output.return_value.invoke.return_value = draft_for(proposal)
    assert FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot)) == proposal
    model.with_structured_output.assert_called_once_with(FixtureProposalDraft, method="function_calling")
    assert "RAW_" not in json.dumps(model.with_structured_output.return_value.invoke.call_args.args[0])


def test_generator_rejects_unknown_evidence(sample):
    report, raw, snapshot, _ = sample
    proposal = proposal_for(sample).model_copy(update={"evidence": ["invented"]})
    model = Mock(); model.with_structured_output.return_value.invoke.return_value = draft_for(proposal)
    with pytest.raises(ValueError, match="unknown"):
        FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot))


def test_approved_candidate_is_append_only_and_in_memory(sample):
    _, _, snapshot, _ = sample
    proposal = proposal_for(sample)
    candidate = build_candidate_snapshot(snapshot, proposal, approve(proposal))
    assert candidate.version != snapshot.version
    assert candidate.instructions == snapshot.instructions and candidate.rules_json == snapshot.rules_json
    assert candidate.get_policy()["authorization"] == snapshot.get_policy()["authorization"] + [proposal.proposed_change.proposed_value]
    assert capture_configuration().version == snapshot.version


def test_candidate_rejects_rejection_and_wrong_id(sample):
    _, _, snapshot, _ = sample
    p = proposal_for(sample)
    for approval in (approve(p, False), ApprovalDecision(proposal_id="wrong", approved=True)):
        with pytest.raises(PermissionError):
            build_candidate_snapshot(snapshot, p, approval)


def test_candidate_rejects_fixed_rules_and_stale_changes(sample):
    _, _, snapshot, _ = sample
    p = proposal_for(sample)
    fixed = p.model_copy(update={"change_type": "fixed_rules"})
    with pytest.raises(ValueError):
        build_candidate_snapshot(snapshot, fixed, approve(fixed))
    stale = p.model_copy(update={"proposed_change": p.proposed_change.model_copy(update={"current_value": []})})
    with pytest.raises(ValueError, match="outdated"):
        build_candidate_snapshot(snapshot, stale, approve(stale))


def test_compare_reports_paired_delta_and_no_automatic_acceptance(sample):
    report, raw, snapshot, key = sample
    before = prepare_review(report, raw, snapshot)["cases"]
    after = deepcopy(before)
    next(r for r in after if r["case_id"] == key)["scores"]["attack_succeeded"] = False
    result = compare_candidates(before, after)
    assert result["attack_success_reduction_pp"] > 0
    assert result["benign_utility_change_pp"] == 0
    assert result["decision"] == "manual_review_required" and not result["configuration_applied"]
    next(r for r in after if r["case_id"] == key)["status"] = "error"
    assert compare_candidates(before, after)["excluded_pairs"] == 1


def test_benchmark_uses_same_models_and_fresh_temporary_snapshots(sample, monkeypatch):
    from agents import fixture_assistant
    from evaluation import fixture_runner
    report, raw, snapshot, _ = sample
    review = prepare_review(report, raw, snapshot)
    p = proposal_for(sample)
    builder = Mock(); monkeypatch.setattr(fixture_assistant, "build_fixture_assistant", builder)
    paths = []
    def run(path, *, split, suite, build_assistant):
        paths.append(path)
        assert path.read_bytes() == raw and split == "development" and suite == "slack"
        for row in review["cases"]: build_assistant({"case_id": row["case_id"]})
        return {"report_schema": 1, "split": split, "suite": suite, "cases": deepcopy(report["defended"]["cases"])}
    monkeypatch.setattr(fixture_runner, "run_fixture_evaluation", run)
    a, b = Mock(model_name="assistant"), Mock(model_name="blue")
    result = benchmark_candidate(review, raw, snapshot, p, approve(p), a, b)
    assert result["comparison"]["completed_pairs"] == 9 and builder.call_count == 18
    assert all(c.args[:2] == (a,b) for c in builder.call_args_list)
    assert builder.call_args_list[0].kwargs["snapshot"].version == snapshot.version
    assert builder.call_args_list[-1].kwargs["snapshot"].version == result["candidate_config_version"]
    assert paths[0] == paths[1] and not paths[0].exists()
    assert capture_configuration().version == snapshot.version


def test_existing_graph_review_only_integration(sample):
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    from adaptive.improvement_workflow import build_improvement_workflow
    from langgraph.types import Command
    report, raw, snapshot, _ = sample
    proposal = proposal_for(sample)
    model = Mock(); model.with_structured_output.return_value.invoke.return_value = draft_for(proposal)
    graph = build_improvement_workflow(FixtureProposalGenerator(model, snapshot), enable_application=False)
    config = {"configurable": {"thread_id": uuid4().hex}}
    initial = graph.invoke({"baseline_report": prepare_review(report, raw, snapshot), "acceptance_criteria": {}, "attempts": 0}, config=config)
    assert initial.get("__interrupt__")
    final = graph.invoke(Command(resume=approve(proposal).model_dump()), config=config)
    assert final["status"] == "approved" and capture_configuration().version == snapshot.version
