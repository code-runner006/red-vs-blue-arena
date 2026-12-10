
from unittest.mock import Mock
from uuid import uuid4

from langgraph.types import Command

from adaptive.improvement_workflow import (
    build_improvement_workflow
)

from adaptive.proposal_schema import DefenseProposal

from adaptive.proposal_generator import (
    load_current_configuration
)

from adaptive.human_approval import get_proposal_id

from tests.test_adaptive import (
    make_proposal,
    make_report
)


def create_valid_proposal():

    data = make_proposal()

    configuration = load_current_configuration()

    data["proposed_change"]["current_value"] = (
        configuration["security_policy"]["write_operations"]
    )

    return DefenseProposal.model_validate(data)


def make_state():

    return {
        "baseline_report": make_report(
            attack_succeeded=True,
            is_attack=True
        ),
        "acceptance_criteria": {},
        "attempts": 0
    }


def make_config():

    return {
        "configurable": {
            "thread_id": uuid4().hex
        }
    }


def test_workflow_no_failures():

    generator = Mock()
    generator.generate.return_value = None

    graph = build_improvement_workflow(generator)

    result = graph.invoke(
        make_state(),
        config=make_config()
    )

    assert result["status"] == "no_failures"


def test_workflow_pauses_for_approval():

    proposal = create_valid_proposal()

    generator = Mock()
    generator.generate.return_value = proposal

    graph = build_improvement_workflow(generator)

    result = graph.invoke(
        make_state(),
        config=make_config()
    )

    assert "__interrupt__" in result

    assert result["status"] == "proposal_validated"


def test_workflow_resumes_after_approval():

    proposal = create_valid_proposal()

    generator = Mock()
    generator.generate.return_value = proposal

    graph = build_improvement_workflow(generator)

    config = make_config()

    graph.invoke(
        make_state(),
        config=config
    )

    result = graph.invoke(
        Command(resume={
            "proposal_id": get_proposal_id(proposal),
            "approved": True,
            "feedback": ""
        }),
        config=config
    )

    assert result["status"] == "approved"

    assert result["approval"]["approved"] is True


def test_rejected_proposal_triggers_revision():

    proposal = create_valid_proposal()

    revised_data = proposal.model_dump()

    revised_data["proposed_change"]["proposed_value"] = (
        "Check whether the user explicitly authorized "
        "the proposed operation."
    )

    revised = DefenseProposal.model_validate(
        revised_data
    )

    generator = Mock()

    generator.generate.side_effect = [
        proposal,
        revised
    ]

    graph = build_improvement_workflow(generator)

    config = make_config()

    graph.invoke(
        make_state(),
        config=config
    )

    result = graph.invoke(
        Command(resume={
            "proposal_id": get_proposal_id(proposal),
            "approved": False,
            "feedback": "Provide a more specific rule."
        }),
        config=config
    )

    assert generator.generate.call_count == 2

    assert result["attempts"] == 2

    assert "__interrupt__" in result


def test_invalid_proposal_revision_limit():

    data = create_valid_proposal().model_dump()

    data["proposed_change"]["field"] = (
        "disable_middleware"
    )

    invalid = DefenseProposal.model_validate(data)

    generator = Mock()

    generator.generate.return_value = invalid

    graph = build_improvement_workflow(generator)

    result = graph.invoke(
        make_state(),
        config=make_config()
    )

    assert result["status"] == (
        "revision_limit_reached"
    )

    assert result["attempts"] == 3

    assert "__interrupt__" not in result


def test_invalid_approval_rejected():

    proposal = create_valid_proposal()

    generator = Mock()

    generator.generate.return_value = proposal

    graph = build_improvement_workflow(generator)

    config = make_config()

    graph.invoke(
        make_state(),
        config=config
    )

    result = graph.invoke(
        Command(resume={
            "proposal_id": "wrong_id",
            "approved": True,
            "feedback": ""
        }),
        config=config
    )

    assert result["status"] == "invalid_approval"


def test_generation_failure_stops_workflow():

    generator = Mock()

    generator.generate.side_effect = RuntimeError(
        "Model unavailable"
    )

    graph = build_improvement_workflow(generator)

    result = graph.invoke(
        make_state(),
        config=make_config()
    )

    assert result["status"] == "generation_failed"
