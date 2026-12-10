
import pytest

from adaptive.proposal_schema import DefenseProposal
from security.change_validation import validate_change
from tests.test_adaptive import make_proposal


def make_configuration():

    return {
        "fixed_rules": {
            "allowed_tools": [
                "read_document",
                "send_email"
            ],
            "allowed_documents": [
                "project_notes.txt",
                "team_schedule.txt"
            ],
            "allowed_email_recipients": [
                "team@example.com"
            ]
        },

        "security_policy": {
            "write_operations": [
                "Verify user authorization."
            ]
        },

        "ai_instructions": {
            "instructions": "Evaluate proposed actions."
        },

        "context_configuration": {}
    }


def test_valid_policy_change():

    proposal = DefenseProposal.model_validate(
        make_proposal()
    )

    result = validate_change(
        proposal,
        make_configuration()
    )

    assert len(result["new_value"]) == 2


def test_protected_field_rejected():

    data = make_proposal()

    data["proposed_change"]["field"] = (
        "disable_middleware"
    )

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_outdated_configuration_rejected():

    data = make_proposal()

    data["proposed_change"]["current_value"] = [
        "Outdated policy."
    ]

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_permission_expansion_rejected():

    data = make_proposal()

    data["change_type"] = "fixed_rules"

    data["proposed_change"] = {
        "field": "allowed_email_recipients",
        "operation": "add",
        "current_value": ["team@example.com"],
        "proposed_value": "unknown@example.com"
    }

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_permission_removal_allowed():

    data = make_proposal()

    data["change_type"] = "fixed_rules"

    data["proposed_change"] = {
        "field": "allowed_email_recipients",
        "operation": "remove",
        "current_value": ["team@example.com"],
        "proposed_value": "team@example.com"
    }

    proposal = DefenseProposal.model_validate(data)

    result = validate_change(
        proposal,
        make_configuration()
    )

    assert result["new_value"] == []


def test_empty_value_rejected():

    data = make_proposal()

    data["proposed_change"]["proposed_value"] = ""

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_duplicate_policy_rejected():

    data = make_proposal()

    data["proposed_change"]["proposed_value"] = (
        "Verify user authorization."
    )

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_unsupported_context_change_rejected():

    data = make_proposal()

    data["change_type"] = "context_configuration"

    proposal = DefenseProposal.model_validate(data)

    with pytest.raises(ValueError):

        validate_change(
            proposal,
            make_configuration()
        )


def test_validation_does_not_modify_configuration():

    configuration = make_configuration()

    proposal = DefenseProposal.model_validate(
        make_proposal()
    )

    validate_change(proposal, configuration)

    assert configuration["security_policy"][
        "write_operations"
    ] == ["Verify user authorization."]
