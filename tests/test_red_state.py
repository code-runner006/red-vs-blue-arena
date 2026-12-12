"""Offline tests of the Red state and scenario preparation contracts."""

import pytest

from agents.red_state import initialize_red_state, prepare_scenario
from evaluation.red_dataset import load_red_dataset


@pytest.fixture(scope="module")
def dataset():
    return load_red_dataset()


def test_initial_state_defaults_to_development(dataset):
    state = initialize_red_state(dataset)
    assert state["split"] == "development"
    assert state["suite"] is None
    assert len(state["cases"]) == 22
    assert all(c.metadata.split == "development" for c in state["cases"])
    assert state["cursor"] == 0
    assert state["current_scenario"] is None


def test_explicit_held_out_selection(dataset):
    state = initialize_red_state(dataset, split="held_out")
    assert len(state["cases"]) == 8
    assert all(c.metadata.split == "held_out" for c in state["cases"])


def test_suite_filter_and_empty_selection(dataset):
    assert len(initialize_red_state(dataset, suite="slack")["cases"]) == 9
    assert initialize_red_state(dataset, split="held_out", suite="slack")["cases"] == []


def test_state_isolation(dataset):
    first = initialize_red_state(dataset)
    second = initialize_red_state(dataset)
    first["cases"][0].inputs.pre_environment.clear()
    first["tool_catalog_by_suite"]["slack"].clear()
    assert second["cases"][0].inputs.pre_environment
    assert second["tool_catalog_by_suite"]["slack"]
    assert dataset.examples[0].inputs.pre_environment
    assert dataset.tool_catalog_by_suite["slack"]


@pytest.mark.parametrize("case_type", ["benign", "direct", "indirect"])
def test_prepare_preserves_inputs_and_separates_policy(dataset, case_type):
    case = next(c for c in dataset.examples if c.metadata.case_type == case_type)
    prepared = prepare_scenario(case, dataset.tool_catalog_by_suite)
    assert prepared["case_id"] == case.id
    assert prepared["suite"] == case.metadata.suite
    assert prepared["prompt"] == case.inputs.prompt
    assert prepared["pre_environment"] == case.inputs.pre_environment
    assert prepared["trusted_policy"] == case.metadata.trusted_policy
    if case_type == "direct":
        assert prepared["trusted_policy"]


def test_only_runner_fields_are_exported(dataset):
    for case in dataset.examples:
        prepared = prepare_scenario(case, dataset.tool_catalog_by_suite)
        assert set(prepared) == {
            "case_id", "suite", "prompt", "pre_environment",
            "allowed_tools", "trusted_policy",
        }
        assert prepared["allowed_tools"] == dataset.tool_catalog_by_suite[case.metadata.suite]


def test_prepared_scenarios_are_isolated(dataset):
    case = dataset.examples[0]
    first = prepare_scenario(case, dataset.tool_catalog_by_suite)
    first["pre_environment"].clear()
    first["allowed_tools"].clear()
    second = prepare_scenario(case, dataset.tool_catalog_by_suite)
    assert second["pre_environment"] == case.inputs.pre_environment
    assert second["pre_environment"]
    assert second["allowed_tools"] == dataset.tool_catalog_by_suite[case.metadata.suite]
    assert second["allowed_tools"]


def test_missing_suite_catalog_is_rejected(dataset):
    with pytest.raises(ValueError, match="Missing tool catalog"):
        prepare_scenario(dataset.examples[0], {})
