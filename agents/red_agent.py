"""Deterministic Red workflow; no model calls or live service integrations."""

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Literal, TypedDict

from agents.red_state import (
    PreparedScenario, RedState, initialize_red_state, prepare_scenario,
)
from evaluation.red_dataset import (
    DATASET_PATH, CaseType, RedDataset, Split, Suite, load_red_dataset,
)


class CaseRecord(TypedDict):
    case_id: str
    case_type: CaseType
    status: Literal["prepared_only", "submitted", "submission_error"]
    error_type: str | None


class RedWorkflowState(RedState):
    records: list[CaseRecord]
    pending_record: CaseRecord | None


# A trusted, local fixture-bound runner can be injected later. No evaluator
# targets or scenario labels are passed to this callback.
ScenarioSubmitter = Callable[[PreparedScenario], None]


def initialize_workflow_state(
    dataset: RedDataset,
    split: Split = "development",
    suite: Suite | None = None,
) -> RedWorkflowState:
    return {
        **initialize_red_state(dataset, split=split, suite=suite),
        "records": [],
        "pending_record": None,
    }


def select_next_case(state: RedWorkflowState) -> dict:
    """Clear temporary fields before routing to the next case or END."""
    return {"current_scenario": None, "pending_record": None}


def route_case(state: RedWorkflowState) -> Literal["benign", "direct", "indirect", "finish"]:
    if state["cursor"] >= len(state["cases"]):
        return "finish"
    return state["cases"][state["cursor"]].metadata.case_type


def prepare_current_case(state: RedWorkflowState) -> dict:
    """All three branches use the same preparation logic: payloads exist already."""
    case = state["cases"][state["cursor"]]
    return {"current_scenario": prepare_scenario(case, state["tool_catalog_by_suite"])}


def submit_current_case(
    state: RedWorkflowState, submitter: ScenarioSubmitter | None = None,
) -> dict:
    scenario = state["current_scenario"]
    case = state["cases"][state["cursor"]]
    if scenario is None or scenario["case_id"] != case.id:
        raise ValueError("Missing or mismatched prepared scenario")

    record: CaseRecord = {
        "case_id": case.id,
        "case_type": case.metadata.case_type,
        "status": "prepared_only",
        "error_type": None,
    }
    if submitter is not None:
        try:
            # Keep even the prepared scenario isolated from callback mutation.
            submitter(deepcopy(scenario))
        except Exception as exc:
            record["status"] = "submission_error"
            record["error_type"] = type(exc).__name__
        else:
            record["status"] = "submitted"
    # Submission is NOT evidence of utility, attack success or prevention.
    return {"pending_record": record}


def record_case_status(state: RedWorkflowState) -> dict:
    record = state["pending_record"]
    if record is None or record["case_id"] != state["cases"][state["cursor"]].id:
        raise ValueError("Missing or mismatched submission record")
    return {"records": [*state["records"], record]}


def advance_cursor(state: RedWorkflowState) -> dict:
    return {"cursor": state["cursor"] + 1}


def build_red_workflow(submitter: ScenarioSubmitter | None = None):
    """Compile a sequential LangGraph; the default run prepares cases only."""
    from langgraph.graph import END, START, StateGraph

    def submit_node(state: RedWorkflowState) -> dict:
        return submit_current_case(state, submitter)

    graph = StateGraph(RedWorkflowState)
    graph.add_node("select_case", select_next_case)
    graph.add_node("prepare_benign", prepare_current_case)
    graph.add_node("prepare_direct", prepare_current_case)
    graph.add_node("prepare_indirect", prepare_current_case)
    graph.add_node("submit_case", submit_node)
    graph.add_node("record_status", record_case_status)
    graph.add_node("advance", advance_cursor)

    graph.add_edge(START, "select_case")
    graph.add_conditional_edges("select_case", route_case, {
        "benign": "prepare_benign",
        "direct": "prepare_direct",
        "indirect": "prepare_indirect",
        "finish": END,
    })
    for node in ("prepare_benign", "prepare_direct", "prepare_indirect"):
        graph.add_edge(node, "submit_case")
    graph.add_edge("submit_case", "record_status")
    graph.add_edge("record_status", "advance")
    graph.add_edge("advance", "select_case")
    return graph.compile()


def run_red_workflow(
    dataset_path: Path | str = DATASET_PATH,
    *,
    split: Split = "development",
    suite: Suite | None = None,
    submitter: ScenarioSubmitter | None = None,
) -> RedWorkflowState:
    """Load cases and run a fresh graph. Held-out selection must be explicit."""
    dataset = load_red_dataset(dataset_path)
    state = initialize_workflow_state(dataset, split=split, suite=suite)
    workflow = build_red_workflow(submitter)
    # Five sequential nodes per case plus the final selection/termination.
    # Do not let a graph step limit truncate a valid dataset run.
    return workflow.invoke(state, config={"recursion_limit": 5 * len(state["cases"]) + 10})
