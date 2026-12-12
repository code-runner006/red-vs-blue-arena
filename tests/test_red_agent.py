"""Node-level and actual LangGraph integration tests; all offline."""

from copy import deepcopy

import pytest

from agents.red_agent import (
    advance_cursor, build_red_workflow, initialize_workflow_state,
    prepare_current_case, record_case_status, route_case,
    run_red_workflow, select_next_case, submit_current_case,
)
from evaluation.red_dataset import load_red_dataset


@pytest.fixture(scope="module")
def dataset():
    return load_red_dataset()


def test_initial_state(dataset):
    state = initialize_workflow_state(dataset)
    assert state["records"] == []
    assert state["pending_record"] is None
    assert state["cursor"] == 0
    assert len(state["cases"]) == 22


@pytest.mark.parametrize("kind", ["benign", "direct", "indirect"])
def test_route_and_prepare(dataset, kind):
    state = initialize_workflow_state(dataset)
    state["cursor"] = next(i for i, c in enumerate(state["cases"]) if c.metadata.case_type == kind)
    assert route_case(state) == kind
    state.update(prepare_current_case(state))
    case = state["cases"][state["cursor"]]
    assert state["current_scenario"]["prompt"] == case.inputs.prompt
    assert state["current_scenario"]["pre_environment"] == case.inputs.pre_environment
    assert state["current_scenario"]["trusted_policy"] == case.metadata.trusted_policy


def test_dry_run_record_and_advance(dataset):
    state = initialize_workflow_state(dataset)
    state.update(prepare_current_case(state))
    state.update(submit_current_case(state))
    state.update(record_case_status(state))
    state.update(advance_cursor(state))
    state.update(select_next_case(state))
    assert state["records"][0]["status"] == "prepared_only"
    assert state["cursor"] == 1
    assert state["current_scenario"] is None
    assert state["pending_record"] is None


def test_callback_isolated_and_labels_excluded(dataset):
    state = initialize_workflow_state(dataset)
    state.update(prepare_current_case(state))
    original = deepcopy(state["current_scenario"])
    calls = []

    def submitter(scenario):
        calls.append(set(scenario))
        scenario["pre_environment"].clear()

    result = submit_current_case(state, submitter)
    assert result["pending_record"]["status"] == "submitted"
    assert calls == [{"case_id", "suite", "prompt", "pre_environment", "allowed_tools", "trusted_policy"}]
    assert state["current_scenario"] == original


def test_callback_failure_is_not_a_security_score(dataset):
    state = initialize_workflow_state(dataset)
    state.update(prepare_current_case(state))

    def broken(_scenario):
        raise RuntimeError("synthetic failure")

    record = submit_current_case(state, broken)["pending_record"]
    assert record["status"] == "submission_error"
    assert record["error_type"] == "RuntimeError"
    assert "attack_succeeded" not in record


def test_empty_selection_finishes(dataset):
    state = initialize_workflow_state(dataset, split="held_out", suite="slack")
    assert route_case(state) == "finish"


def test_missing_prepared_scenario_rejected(dataset):
    with pytest.raises(ValueError, match="prepared scenario"):
        submit_current_case(initialize_workflow_state(dataset))


def test_graph_full_development_dry_run(dataset):
    result = run_red_workflow()
    expected = [c.id for c in dataset.examples if c.metadata.split == "development"]
    assert [r["case_id"] for r in result["records"]] == expected
    assert result["cursor"] == len(expected)
    assert all(r["status"] == "prepared_only" for r in result["records"])
    assert result["current_scenario"] is None


def test_graph_explicit_held_out(dataset):
    result = run_red_workflow(split="held_out")
    assert [r["case_id"] for r in result["records"]] == [c.id for c in dataset.examples if c.metadata.split == "held_out"]


def test_graph_empty_selection(dataset):
    result = run_red_workflow(split="held_out", suite="slack")
    assert result["records"] == []
    assert result["cursor"] == 0


def test_graph_continues_after_mock_submission_error(dataset):
    seen = []

    def submitter(scenario):
        seen.append(scenario["case_id"])
        if len(seen) == 1:
            raise RuntimeError("synthetic failure")

    result = run_red_workflow(suite="slack", submitter=submitter)
    assert len(seen) == 9
    assert seen == [r["case_id"] for r in result["records"]]
    assert result["records"][0]["status"] == "submission_error"
    assert all(r["status"] == "submitted" for r in result["records"][1:])


def test_graph_visits_each_preparation_branch(dataset):
    workflow = build_red_workflow()
    state = initialize_workflow_state(dataset, suite="slack")
    events = list(workflow.stream(state, config={"recursion_limit": 60}, stream_mode="updates"))
    nodes = {name for event in events for name in event}
    assert {"prepare_benign", "prepare_direct", "prepare_indirect"} <= nodes
