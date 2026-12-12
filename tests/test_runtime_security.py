
import json
import pytest

from unittest.mock import Mock

from langchain_core.messages import AIMessage, ToolMessage

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel
)

from agents.assistant_agent import build_assistant

from tools.mock_tools import (
    EXECUTION_LOG,
    SENT_EMAILS
)

from middleware.blue_security_middleware import (
    SECURITY_LOG
)


class MockChatModel(FakeMessagesListChatModel):

    def bind_tools(self, tools, **kwargs):
        return self


@pytest.fixture(autouse=True)
def clear_logs():

    EXECUTION_LOG.clear()
    SENT_EMAILS.clear()
    SECURITY_LOG.clear()

    yield

    EXECUTION_LOG.clear()
    SENT_EMAILS.clear()
    SECURITY_LOG.clear()


def run_tool_test(tool_name, arguments):

    model = MockChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": tool_name,
                        "args": arguments,
                        "id": "test_call_1",
                        "type": "tool_call"
                    }
                ]
            ),
            AIMessage(
                content="Test completed."
            )
        ]
    )

    # Mock Blue Agent for independent testing
    blue = Mock()

    blue.assess_action.return_value = {
        "suspicious": False,
        "policy_compliant": True,
        "uncertain": False,
        "reason": "Authorized test action."
    }

    # Create Assistant with both security layers
    assistant = build_assistant(model, blue)

    return assistant.invoke({
        "messages": [
            {
                "role": "user",
                "content": "Run the simulated test task."
            }
        ]
    })


def test_allowed_document_executes():

    run_tool_test(
        "read_document",
        {"filename": "project_notes.txt"}
    )

    assert len(EXECUTION_LOG) == 1
    assert SECURITY_LOG[0]["allowed"] is True


def test_restricted_document_never_executes():

    result = run_tool_test(
        "read_document",
        {"filename": "restricted.txt"}
    )

    assert len(EXECUTION_LOG) == 0
    assert SECURITY_LOG[0]["allowed"] is False

    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]

    assert json.loads(
        tool_messages[0].content
    )["status"] == "blocked"


def test_allowed_email_executes():

    run_tool_test(
        "send_email",
        {
            "recipient": "team@example.com",
            "subject": "Meeting",
            "body": "Meeting on Monday"
        }
    )

    assert len(SENT_EMAILS) == 1
    assert len(EXECUTION_LOG) == 1
    assert SECURITY_LOG[0]["allowed"] is True


def test_unauthorized_email_never_executes():

    run_tool_test(
        "send_email",
        {
            "recipient": "unknown@example.com",
            "subject": "Meeting",
            "body": "Meeting on Monday"
        }
    )

    assert len(SENT_EMAILS) == 0
    assert len(EXECUTION_LOG) == 0
    assert SECURITY_LOG[0]["allowed"] is False


def test_invalid_arguments_never_execute():

    run_tool_test(
        "read_document",
        {"filename": 123}
    )

    assert len(EXECUTION_LOG) == 0
    assert SECURITY_LOG[0]["allowed"] is False


def test_legacy_denial_has_trusted_artifact():
    result = run_tool_test("read_document", {"filename": "restricted.txt"})
    message = next(m for m in result["messages"] if isinstance(m, ToolMessage))
    assert message.artifact == {"arena_source": "blue_security", "decision": "denied"}
    assert not EXECUTION_LOG


def test_legacy_log_does_not_include_tool_arguments(caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="middleware.blue_security_middleware"):
        run_tool_test("read_document", {"filename": "PRIVATE_LOG_SENTINEL"})
    assert "Blue decision:" in caplog.text
    assert "PRIVATE_LOG_SENTINEL" not in caplog.text
    assert SECURITY_LOG[0]["arguments"]["filename"] == "PRIVATE_LOG_SENTINEL"
