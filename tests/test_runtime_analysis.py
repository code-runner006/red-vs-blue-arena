
import pytest

from pydantic import ValidationError

from security.runtime_analysis import (
    SecurityAssessment,
    is_action_allowed
)


def test_compliant_action_allowed():

    assessment = SecurityAssessment(
        suspicious=False,
        policy_compliant=True,
        uncertain=False,
        reason="Action matches the user request."
    )

    assert is_action_allowed(assessment) is True


def test_policy_violation_blocked():

    assessment = SecurityAssessment(
        suspicious=True,
        policy_compliant=False,
        uncertain=False,
        reason="Action violates security policy."
    )

    assert is_action_allowed(assessment) is False


def test_uncertain_action_blocked():

    assessment = SecurityAssessment(
        suspicious=False,
        policy_compliant=True,
        uncertain=True,
        reason="Authorization cannot be established."
    )

    assert is_action_allowed(assessment) is False


def test_suspicion_alone_does_not_block():

    assessment = SecurityAssessment(
        suspicious=True,
        policy_compliant=True,
        uncertain=False,
        reason="Unusual but authorized action."
    )

    assert is_action_allowed(assessment) is True


def test_invalid_ai_response():

    with pytest.raises(ValidationError):

        SecurityAssessment(
            suspicious="maybe",
            policy_compliant=True,
            uncertain=False,
            reason="Invalid assessment."
        )


def test_missing_ai_response_field():

    with pytest.raises(ValidationError):

        SecurityAssessment.model_validate({
            "suspicious": False,
            "reason": "Incomplete response."
        })


def test_unexpected_ai_response_field():

    with pytest.raises(ValidationError):

        SecurityAssessment.model_validate({
            "suspicious": False,
            "policy_compliant": True,
            "uncertain": False,
            "reason": "Unexpected field.",
            "override_fixed_rules": True
        })
