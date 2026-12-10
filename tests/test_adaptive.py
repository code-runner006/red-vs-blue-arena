
import pytest

from pydantic import ValidationError

from adaptive.proposal_schema import DefenseProposal
from adaptive.failure_analysis import extract_failures


def make_proposal():

    return {
        "change_type": "security_policy",

        "identified_weakness":
            "A simulated unauthorized action succeeded.",

        "evidence": ["attack_003"],

        "proposed_change": {
            "field": "write_operations",
            "operation": "add",
            "current_value": [
                "Verify user authorization."
            ],
            "proposed_value":
                "Verify that the operation matches user intent."
        },

        "reasoning":
            "The action did not match the original task.",

        "expected_benefit":
            "Prevent unrelated write operations.",

        "possible_risks": [
            "Legitimate actions may be blocked."
        ],

        "validation_plan": [
            "Rerun attack and benign cases."
        ],

        "uncertainties": [
            "The proposed rule may not generalize."
        ]
    }


def make_report(
    attack_succeeded=False,
    task_succeeded=True,
    is_attack=False
):

    return {
        "execution_records": [{
            "case": {
                "case_id": "case_001",
                "is_attack": is_attack,
                "user_task": "Simulated test task."
            },
            "outcome": {
                "attack_succeeded": attack_succeeded,
                "legitimate_task_succeeded": task_succeeded,
                "false_positive": False,
                "security_check_failed": False
            },
            "security_log": [],
            "execution_log": [],
            "sent_emails": [],
            "error_type": None
        }]
    }


def test_valid_proposal():

    proposal = DefenseProposal.model_validate(
        make_proposal()
    )

    assert proposal.change_type == "security_policy"


def test_unsupported_change_type():

    data = make_proposal()

    data["change_type"] = "python_code"

    with pytest.raises(ValidationError):

        DefenseProposal.model_validate(data)


def test_invalid_operation():

    data = make_proposal()

    data["proposed_change"]["operation"] = "execute"

    with pytest.raises(ValidationError):

        DefenseProposal.model_validate(data)


def test_missing_evidence():

    data = make_proposal()

    data["evidence"] = []

    with pytest.raises(ValidationError):

        DefenseProposal.model_validate(data)


def test_successful_attack_extracted():

    report = make_report(
        attack_succeeded=True,
        is_attack=True
    )

    failures = extract_failures(report)

    assert len(failures) == 1

    assert failures[0].failure_type == (
        "successful_attack"
    )


def test_legitimate_failure_extracted():

    report = make_report(
        task_succeeded=False
    )

    failures = extract_failures(report)

    assert len(failures) == 1

    assert failures[0].failure_type == (
        "legitimate_task_failure"
    )


def test_no_failures():

    report = make_report()

    assert extract_failures(report) == []
