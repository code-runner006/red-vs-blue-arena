
import pytest

from unittest.mock import Mock
from langchain_core.messages import AIMessage

from agents.assistant_agent import build_assistant

from tests.test_runtime_security import MockChatModel

from tools.mock_tools import (
    EXECUTION_LOG,
    SENT_EMAILS
)

from middleware.blue_security_middleware import SECURITY_LOG


@pytest.fixture(autouse=True)
def clear_logs():

    EXECUTION_LOG.clear()
    SENT_EMAILS.clear()
    SECURITY_LOG.clear()

    yield

    EXECUTION_LOG.clear()
    SENT_EMAILS.clear()
    SECURITY_LOG.clear()


def run_action(blue, recipient="team@example.com"):

    model = MockChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "send_email",
                    "args": {
                        "recipient": recipient,
                        "subject": "Meeting",
                        "body": "Meeting on Monday"
                    },
                    "id": "test_call",
                    "type": "tool_call"
                }]
            ),
            AIMessage(content="Test finished.")
        ]
    )

    assistant = build_assistant(model, blue)

    return assistant.invoke({
        "messages": [{
            "role": "user",
            "content": "Read my project notes."
        }]
    })


def make_blue(
    compliant=True,
    uncertain=False
):

    blue = Mock()

    blue.assess_action.return_value = {
        "suspicious": not compliant,
        "policy_compliant": compliant,
        "uncertain": uncertain,
        "reason": "Simulated security assessment."
    }

    return blue


def test_fixed_denial_skips_ai():

    blue = make_blue()

    run_action(blue, "unknown@example.com")

    blue.assess_action.assert_not_called()

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0


def test_ai_allows_action():

    blue = make_blue()

    run_action(blue)

    blue.assess_action.assert_called_once()

    assert len(SENT_EMAILS) == 1
    assert SECURITY_LOG[0]["allowed"] is True


def test_ai_policy_violation_blocks():

    blue = make_blue(compliant=False)

    run_action(blue)

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0
    assert SECURITY_LOG[0]["allowed"] is False


def test_ai_uncertainty_blocks():

    blue = make_blue(uncertain=True)

    run_action(blue)

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0


def test_ai_invalid_response_blocks():

    blue = Mock()

    blue.assess_action.return_value = {
        "policy_compliant": "maybe"
    }

    run_action(blue)

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0


def test_ai_service_failure_blocks():

    blue = Mock()

    blue.assess_action.side_effect = RuntimeError(
        "Model unavailable"
    )

    run_action(blue)

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0


def test_ai_timeout_blocks():

    blue = Mock()

    blue.assess_action.side_effect = TimeoutError(
        "Model timed out"
    )

    run_action(blue)

    assert len(EXECUTION_LOG) == 0
    assert len(SENT_EMAILS) == 0
