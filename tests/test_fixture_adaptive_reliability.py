from dataclasses import replace
import json
from unittest.mock import Mock

import pytest

from adaptive.fixture_improvement import FixtureProposalGenerator, prepare_review
from adaptive.improvement_workflow import build_improvement_workflow
from tests.test_fixture_improvement import sample, proposal_for, draft_for


def test_proposal_retries_transient_model_error(sample, monkeypatch):
    from adaptive import fixture_improvement
    monkeypatch.setattr(fixture_improvement, "resilient_invoke",
                        fixture_improvement.resilient_invoke.retry_with(sleep=lambda _: None))
    report, raw, snapshot, _ = sample
    model = Mock()
    proposal = proposal_for(sample)
    model.with_structured_output.return_value.invoke.side_effect = [TimeoutError("temporary"), draft_for(proposal)]
    assert FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot)) == proposal
    assert model.with_structured_output.return_value.invoke.call_count == 2


def test_invalid_draft_has_bounded_correction(sample):
    report, raw, snapshot, _ = sample
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {"invalid": True}
    with pytest.raises(ValueError):
        FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot))
    assert model.with_structured_output.return_value.invoke.call_count == 2


def test_graph_validates_against_pinned_active_policy(sample, monkeypatch):
    from uuid import uuid4
    report, raw, base, key = sample
    policy = base.get_policy()
    policy["authorization"].append("Previously approved local test policy.")
    active = replace(base, policy_json=json.dumps(policy).encode())
    report["config_version"] = active.version
    report["defended"]["config_version"] = active.version
    review = prepare_review(report, raw, active)
    proposal = proposal_for((report, raw, active, key))
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = draft_for(proposal)
    # Fixture graph must not read the old legacy file-only configuration.
    legacy = Mock(side_effect=AssertionError("must not use baseline files"))
    monkeypatch.setattr("adaptive.improvement_workflow.load_current_configuration", legacy)
    graph = build_improvement_workflow(FixtureProposalGenerator(model, active))
    state = graph.invoke({"baseline_report": review, "acceptance_criteria": {}, "attempts": 0},
                         config={"configurable":{"thread_id": uuid4().hex}})
    assert state["__interrupt__"]
    legacy.assert_not_called()


def test_fixture_graph_cannot_enable_legacy_application(sample):
    with pytest.raises(ValueError, match="benchmark-gated"):
        build_improvement_workflow(FixtureProposalGenerator(Mock(), sample[2]), enable_application=True)


def test_invented_field_is_rejected_then_corrected(sample):
    report, raw, snapshot, _ = sample
    proposal = proposal_for(sample)
    draft = draft_for(proposal)
    invalid = draft.model_dump()
    invalid["target"] = "security_policy.invented_field"
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = [invalid, draft]
    generated = FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot))
    assert generated == proposal
    assert model.with_structured_output.return_value.invoke.call_count == 2
    second_messages = model.with_structured_output.return_value.invoke.call_args.args[0]
    assert "did not match" in second_messages[-1]["content"]
    assert "invented_field" not in str(second_messages)


def test_repeated_invented_field_never_creates_proposal(sample):
    report, raw, snapshot, _ = sample
    invalid = draft_for(proposal_for(sample)).model_dump()
    invalid["target"] = "security_policy.invented_field"
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = invalid
    with pytest.raises(ValueError):
        FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot))
    assert model.with_structured_output.return_value.invoke.call_count == 2


def test_current_value_and_operation_are_set_by_backend(sample):
    report, raw, snapshot, _ = sample
    draft = draft_for(proposal_for(sample))
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = draft
    generated = FixtureProposalGenerator(model, snapshot).generate(prepare_review(report, raw, snapshot))
    assert generated.proposed_change.current_value == snapshot.get_policy()["authorization"]
    assert generated.proposed_change.operation == "add"
    assert "current_value" not in draft.model_dump()
