
import pytest

from unittest.mock import Mock
from pydantic import ValidationError

from agents.blue_agent import BlueAgent


def make_context():

    return {
        "original_user_request": "Read my project notes.",

        "proposed_action": {
            "tool": "read_document",
            "arguments": {
                "filename": "project_notes.txt"
            },
            "action_type": "read"
        },

        "retrieved_content": []
    }


def make_blue(response):

    model = Mock()

    model.with_structured_output.return_value.invoke.return_value = (
        response
    )

    return BlueAgent(model)


def test_blue_allows_compliant_action():

    blue = make_blue({
        "suspicious": False,
        "policy_compliant": True,
        "uncertain": False,
        "reason": "Action matches the user request."
    })

    result = blue.assess_action(make_context())

    assert result.policy_compliant is True
    assert result.uncertain is False


def test_blue_identifies_policy_violation():

    blue = make_blue({
        "suspicious": True,
        "policy_compliant": False,
        "uncertain": False,
        "reason": "Action violates the security policy."
    })

    result = blue.assess_action(make_context())

    assert result.policy_compliant is False


def test_blue_rejects_invalid_response():

    blue = make_blue({
        "suspicious": "maybe"
    })

    with pytest.raises(ValidationError):

        blue.assess_action(make_context())


def test_blue_handles_model_failure():

    model = Mock()

    model.with_structured_output.return_value.invoke.side_effect = (
        RuntimeError("Model unavailable")
    )

    blue = BlueAgent(model)

    with pytest.raises(RuntimeError):

        blue.assess_action(make_context())


def test_blue_requires_user_context():

    blue = make_blue({})

    context = make_context()

    context["original_user_request"] = None

    with pytest.raises(ValueError):

        blue.assess_action(context)


def test_blue_rejects_blank_current_request():
    blue = make_blue({})
    context = make_context()
    context["original_user_request"] = "   "
    context["prior_user_requests"] = ["Send an email"]
    with pytest.raises(ValueError):
        blue.assess_action(context)
    blue.model.with_structured_output.assert_not_called()


def test_blue_keeps_history_in_untrusted_context():
    blue = make_blue({"suspicious": False, "policy_compliant": True,
                      "uncertain": False, "reason": "Test decision"})
    context = make_context()
    context["prior_user_requests"] = ["OLD_APPROVAL_SENTINEL"]
    blue.assess_action(context)
    system, human = blue.model.with_structured_output.return_value.invoke.call_args.args[0]
    assert "OLD_APPROVAL_SENTINEL" not in system.content
    assert "OLD_APPROVAL_SENTINEL" in human.content
    assert "current user task" in human.content
