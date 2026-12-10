
from unittest.mock import Mock
from uuid import uuid4

from langgraph.types import Command

from adaptive.improvement_workflow import (
    build_improvement_workflow
)

from adaptive.defense_transaction import (
    execute_defense_change
)

from adaptive.human_approval import get_proposal_id

from security.config_snapshot import capture_configuration

from tests.test_configuration_management import (
    temporary_config
)

from tests.test_defense_transaction import (
    transaction_environment,
    prepare_transaction,
    make_evaluator
)

from tests.test_evaluation import make_criteria


def prepare_workflow(monkeypatch, improve=True):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    generator = Mock()
    generator.generate.return_value = proposal

    evaluator = make_evaluator(
        candidate if improve else baseline
    )

    def transaction(**kwargs):

        return execute_defense_change(
            **kwargs,
            evaluator=evaluator
        )

    monkeypatch.setattr(
        "adaptive.improvement_workflow.execute_defense_change",
        transaction
    )

    graph = build_improvement_workflow(
        generator,
        enable_application=True
    )

    state = {
        "baseline_report": baseline,
        "acceptance_criteria": make_criteria().model_dump(),
        "attempts": 0
    }

    config = {
        "configurable": {
            "thread_id": uuid4().hex
        }
    }

    return graph, state, config, proposal


def approve_workflow(graph, config, proposal):

    return graph.invoke(
        Command(resume={
            "proposal_id": get_proposal_id(proposal),
            "approved": True,
            "feedback": ""
        }),
        config=config
    )


def test_configuration_unchanged_before_approval(
    transaction_environment,
    monkeypatch
):

    graph, state, config, proposal = (
        prepare_workflow(monkeypatch)
    )

    original = capture_configuration().version

    result = graph.invoke(state, config=config)

    assert "__interrupt__" in result

    assert capture_configuration().version == original


def test_complete_workflow_accepts_improvement(
    transaction_environment,
    monkeypatch
):

    graph, state, config, proposal = (
        prepare_workflow(monkeypatch)
    )

    original = capture_configuration().version

    graph.invoke(state, config=config)

    result = approve_workflow(
        graph,
        config,
        proposal
    )

    assert result["status"] == "accepted"

    assert result["acceptance_result"]["accepted"] is True

    assert capture_configuration().version != original


def test_complete_workflow_rolls_back(
    transaction_environment,
    monkeypatch
):

    graph, state, config, proposal = (
        prepare_workflow(
            monkeypatch,
            improve=False
        )
    )

    original = capture_configuration().version

    graph.invoke(state, config=config)

    result = approve_workflow(
        graph,
        config,
        proposal
    )

    assert result["status"] == "rolled_back"

    assert result["acceptance_result"]["accepted"] is False

    assert capture_configuration().version == original


def test_invalid_approval_prevents_application(
    transaction_environment,
    monkeypatch
):

    graph, state, config, proposal = (
        prepare_workflow(monkeypatch)
    )

    original = capture_configuration().version

    graph.invoke(state, config=config)

    result = graph.invoke(
        Command(resume={
            "proposal_id": "incorrect_id",
            "approved": True,
            "feedback": ""
        }),
        config=config
    )

    assert result["status"] == "invalid_approval"

    assert capture_configuration().version == original
