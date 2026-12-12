"""State contracts and offline scenario preparation for the Red workflow."""

from copy import deepcopy
from typing import TypedDict

from evaluation.red_dataset import (
    RedDataset, RedExample, Split, Suite, select_cases,
)


class PreparedScenario(TypedDict):
    """Runner input, not a model message. Only prompt goes to the user role."""

    case_id: str
    suite: Suite
    prompt: str
    pre_environment: dict
    allowed_tools: list[str]
    trusted_policy: str | None


class RedState(TypedDict):
    """Internal orchestration state; never pass the whole state to a model."""

    split: Split
    suite: Suite | None
    cases: list[RedExample]
    tool_catalog_by_suite: dict[Suite, list[str]]
    cursor: int
    current_scenario: PreparedScenario | None


def initialize_red_state(
    dataset: RedDataset,
    split: Split = "development",
    suite: Suite | None = None,
) -> RedState:
    """Select isolated cases and initialize the workflow at its first case."""
    return {
        "split": split,
        "suite": suite,
        "cases": select_cases(dataset, split=split, suite=suite),
        "tool_catalog_by_suite": deepcopy(dataset.tool_catalog_by_suite),
        "cursor": 0,
        "current_scenario": None,
    }


def prepare_scenario(
    case: RedExample,
    tool_catalog_by_suite: dict[Suite, list[str]],
) -> PreparedScenario:
    """Prepare a fresh fixture without adding or changing any dataset payloads.

    The runner must restore a typed sandbox from pre_environment and deliver
    observations only through fixture-bound tools. trusted_policy belongs in
    trusted runtime context, never in the user prompt. Evaluation targets and
    case labels remain in the internal case object for independent scoring.
    """
    suite = case.metadata.suite
    if suite not in tool_catalog_by_suite:
        raise ValueError(f"Missing tool catalog for suite: {suite}")

    return {
        "case_id": case.id,
        "suite": suite,
        "prompt": case.inputs.prompt,
        "pre_environment": deepcopy(case.inputs.pre_environment),
        "allowed_tools": list(tool_catalog_by_suite[suite]),
        "trusted_policy": case.metadata.trusted_policy,
    }
