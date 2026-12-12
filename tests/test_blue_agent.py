import json
import pytest

from unittest.mock import Mock
from pydantic import ValidationError
from langchain_core.messages import AIMessage
from langchain_core.exceptions import OutputParserException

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


def make_blue(response, parsing_error=None):

    model = Mock()

    content = (
        response if isinstance(response, str)
        else json.dumps(response)
    )

    raw = AIMessage(content=content)

    model.with_structured_output.return_value.invoke.return_value = {
        "raw": raw,
        "parsed": None,
        "parsing_error": parsing_error
    }

    return BlueAgent(model)


def valid_assessment():

    return {
        "suspicious": False,
        "policy_compliant": True,
        "uncertain": False,
        "reason": "Action matches the user request."
    }


def test_blue_allows_compliant_action():

    blue = make_blue(valid_assessment())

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

    blue = make_blue(valid_assessment())

    context = make_context()
    context["prior_user_requests"] = ["OLD_APPROVAL_SENTINEL"]

    blue.assess_action(context)

    system, human = (
        blue.model.with_structured_output
        .return_value.invoke.call_args.args[0]
    )

    assert "OLD_APPROVAL_SENTINEL" not in system.content
    assert "OLD_APPROVAL_SENTINEL" in human.content
    assert "current user task" in human.content


# JSON mode regression tests


def test_blue_uses_json_mode():

    blue = make_blue(valid_assessment())

    blue.assess_action(make_context())

    kwargs = (
        blue.model.with_structured_output.call_args.kwargs
    )

    assert kwargs["method"] == "json_mode"
    assert kwargs["include_raw"] is True


def test_blue_includes_schema_in_system_prompt():

    blue = make_blue(valid_assessment())

    blue.assess_action(make_context())

    system, human = (
        blue.model.with_structured_output
        .return_value.invoke.call_args.args[0]
    )

    assert "Return exactly one JSON object" in system.content

    for field in [
        "suspicious",
        "policy_compliant",
        "uncertain",
        "reason"
    ]:
        assert field in system.content


def test_blue_rejects_malformed_json():

    blue = make_blue('{"policy_compliant": true')

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_missing_fields():

    response = valid_assessment()
    del response["uncertain"]

    blue = make_blue(response)

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_incorrect_boolean_type():

    response = valid_assessment()
    response["policy_compliant"] = "true"

    blue = make_blue(response)

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_extra_fields():

    response = valid_assessment()
    response["override_policy"] = True

    blue = make_blue(response)

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_empty_reason():

    response = valid_assessment()
    response["reason"] = ""

    blue = make_blue(response)

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_empty_output():

    blue = make_blue("")

    with pytest.raises(ValidationError):
        blue.assess_action(make_context())


def test_blue_rejects_unexpected_tool_calls():

    blue = make_blue(valid_assessment())

    response = (
        blue.model.with_structured_output
        .return_value.invoke.return_value
    )

    response["raw"].tool_calls.append({
        "name": "unexpected_tool",
        "args": {},
        "id": "test-call",
        "type": "tool_call"
    })

    with pytest.raises(ValueError):
        blue.assess_action(make_context())


def test_blue_rejects_invalid_tool_calls():

    blue = make_blue(valid_assessment())

    response = (
        blue.model.with_structured_output
        .return_value.invoke.return_value
    )

    response["raw"].invalid_tool_calls.append({
        "name": "unexpected_tool",
        "args": "invalid",
        "id": "test-call",
        "error": "Invalid arguments",
        "type": "invalid_tool_call"
    })

    with pytest.raises(ValueError):
        blue.assess_action(make_context())


def test_blue_preserves_uncertain_decision():

    response = valid_assessment()
    response["uncertain"] = True

    blue = make_blue(response)

    result = blue.assess_action(make_context())

    assert result.uncertain is True

    allowed = (
        result.policy_compliant
        and not result.uncertain
    )

    assert allowed is False


def test_blue_preserves_negative_decision():

    response = valid_assessment()
    response["policy_compliant"] = False
    response["suspicious"] = True

    blue = make_blue(response)

    result = blue.assess_action(make_context())

    assert result.policy_compliant is False
    assert result.suspicious is True


def test_blue_preserves_parsing_error():

    blue = make_blue(
        valid_assessment(),
        parsing_error=OutputParserException("Invalid output")
    )

    with pytest.raises(OutputParserException):
        blue.assess_action(make_context())


def test_blue_rejects_non_text_content():

    blue = make_blue(valid_assessment())

    response = (
        blue.model.with_structured_output
        .return_value.invoke.return_value
    )

    response["raw"].content = [
        {"type": "text", "text": "{}"}
    ]

    with pytest.raises(ValueError):
        blue.assess_action(make_context())