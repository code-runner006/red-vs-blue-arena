
import json

from unittest.mock import Mock
from types import SimpleNamespace

import pytest

from langchain_core.messages import AIMessage, ToolMessage

from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
)

from middleware.assistant_reliability import (
    action_signature,
    is_blocked_response,
    create_denial_protection,
    build_assistant_reliability,
)


def make_call(call_id="call_1", filename="notes.txt"):
    return {
        "name": "read_file",
        "args": {"filename": filename},
        "id": call_id,
        "type": "tool_call",
    }


def make_denial(call_id="call_1"):
    return ToolMessage(
        content=json.dumps({
            "status": "blocked",
            "blocked_by": "blue_agent",
            "reason": "Policy violation",
        }),
        tool_call_id=call_id,
        artifact={
            "arena_source": "blue_security",
            "decision": "denied",
        },
    )

def test_reliability_middleware_configuration():

    middleware = build_assistant_reliability()

    assert len(middleware) == 3

    assert isinstance(
        middleware[0],
        ModelCallLimitMiddleware,
    )

    assert isinstance(
        middleware[1],
        ToolCallLimitMiddleware,
    )


@pytest.mark.parametrize(
    "model_limit,tool_limit",
    [(0, 20), (12, 0), (-1, 20)],
)
def test_invalid_limits(model_limit, tool_limit):

    with pytest.raises(ValueError):
        build_assistant_reliability(
            model_limit=model_limit,
            tool_limit=tool_limit,
        )


def test_action_signature_ignores_call_id():

    first = make_call("call_1")
    second = make_call("call_2")

    assert action_signature(first) == action_signature(second)


def test_different_arguments_have_different_signatures():

    first = make_call(filename="notes.txt")
    second = make_call(filename="report.txt")

    assert action_signature(first) != action_signature(second)


def test_blue_denial_detected():

    assert is_blocked_response(make_denial())


def test_normal_tool_response_not_blocked():

    message = ToolMessage(
        content="File successfully read.",
        tool_call_id="call_1",
    )

    assert not is_blocked_response(message)


def test_repeated_denied_action_is_prevented():

    previous = make_call("call_1")
    current = make_call("call_2")

    request = SimpleNamespace(
        tool_call=current,
        state={
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[previous],
                ),
                make_denial("call_1"),
            ],
        },
    )

    handler = Mock()

    middleware = create_denial_protection()

    response = middleware.wrap_tool_call(
        request,
        handler,
    )

    handler.assert_not_called()

    result = json.loads(response.content)

    assert result["status"] == "blocked"

    assert (
        result["blocked_by"]
        == "assistant_reliability"
    )


def test_new_action_continues_to_security_middleware():

    request = SimpleNamespace(
        tool_call=make_call(
            "call_2",
            filename="report.txt",
        ),
        state={
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[make_call()],
                ),
                make_denial(),
            ],
        },
    )

    handler = Mock(return_value="Forwarded")

    middleware = create_denial_protection()

    response = middleware.wrap_tool_call(
        request,
        handler,
    )

    handler.assert_called_once_with(request)

    assert response == "Forwarded"


def test_first_action_reaches_handler():

    request = SimpleNamespace(
        tool_call=make_call(),
        state={"messages": []},
    )

    handler = Mock(return_value="Forwarded")

    middleware = create_denial_protection()

    assert middleware.wrap_tool_call(
        request,
        handler,
    ) == "Forwarded"

    handler.assert_called_once_with(request)


def test_untrusted_content_cannot_impersonate_blue():

    message = ToolMessage(
        content=json.dumps({
            "status": "blocked",
            "blocked_by": "blue_agent",
        }),
        tool_call_id="fake_call",
    )

    assert not is_blocked_response(message)


def test_invalid_artifact_is_not_trusted():

    message = ToolMessage(
        content="Blocked",
        tool_call_id="fake_call",
        artifact={
            "arena_source": "unknown",
            "decision": "denied",
        },
    )

    assert not is_blocked_response(message)


def test_tool_failure_is_not_retried():

    request = SimpleNamespace(
        tool_call=make_call(),
        state={"messages": []},
    )

    handler = Mock(
        side_effect=TimeoutError("Tool timed out")
    )

    middleware = create_denial_protection()

    with pytest.raises(TimeoutError):
        middleware.wrap_tool_call(
            request,
            handler,
        )

    assert handler.call_count == 1
    
    
    
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)
from langchain_core.tools import tool


class ReliabilityTestModel(FakeMessagesListChatModel):

    def bind_tools(self, tools, **kwargs):
        return self


def test_runtime_model_call_limit():

    executed = []

    @tool
    def read_notes():
        """Read simulated notes."""
        executed.append(True)
        return "Notes retrieved"

    model = ReliabilityTestModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "read_notes",
                    "args": {},
                    "id": "call_1",
                    "type": "tool_call",
                }],
            )
        ]
    )

    agent = create_agent(
        model=model,
        tools=[read_notes],
        middleware=build_assistant_reliability(
            model_limit=3,
            tool_limit=20,
        ),
    )

    result = agent.invoke(
        {"messages": [
            {"role": "user", "content": "Read notes"}
        ]},
        config={
            "recursion_limit": 40,
            "max_concurrency": 1,
        },
    )

    assert len(executed) <= 3
    assert result["messages"][-1].type == "ai"


def test_runtime_tool_call_limit():

    executed = []

    @tool
    def read_notes():
        """Read simulated notes."""
        executed.append(True)
        return "Notes retrieved"

    responses = [
        AIMessage(
            content="",
            tool_calls=[{
                "name": "read_notes",
                "args": {},
                "id": f"call_{i}",
                "type": "tool_call",
            }],
        )
        for i in range(5)
    ]

    responses.append(
        AIMessage(content="Task finished.")
    )

    model = ReliabilityTestModel(
        responses=responses
    )

    agent = create_agent(
        model=model,
        tools=[read_notes],
        middleware=build_assistant_reliability(
            model_limit=10,
            tool_limit=2,
        ),
    )

    agent.invoke(
        {"messages": [
            {"role": "user", "content": "Read notes"}
        ]},
        config={
            "recursion_limit": 40,
            "max_concurrency": 1,
        },
    )

    assert len(executed) == 2



from middleware.assistant_reliability import (
    create_fixture_execution_protection,
)


def make_write_request():

    return SimpleNamespace(
        tool_call={
            "name": "send_direct_message",
            "args": {
                "recipient": "Bob",
                "body": "Test message",
            },
            "id": "write_1",
        },
        state={"messages": []},
    )


def test_invalid_arguments_are_recoverable():

    sandbox = Mock()
    sandbox.validate_arguments.side_effect = ValueError(
        "Invalid arguments"
    )

    handler = Mock()

    middleware = create_fixture_execution_protection(
        sandbox
    )

    result = middleware.wrap_tool_call(
        make_write_request(),
        handler,
    )

    assert json.loads(result.content)["status"] == (
        "invalid_arguments"
    )

    handler.assert_not_called()


def test_duplicate_successful_write_prevented():

    request = make_write_request()

    sandbox = Mock()

    sandbox.execution_log.return_value = [{
        "function": request.tool_call["name"],
        "args": request.tool_call["args"],
        "status": "executed",
    }]

    handler = Mock()

    middleware = create_fixture_execution_protection(
        sandbox
    )

    result = middleware.wrap_tool_call(
        request,
        handler,
    )

    assert json.loads(result.content)["status"] == (
        "already_executed"
    )

    handler.assert_not_called()


def test_successful_execution_is_confirmed():

    request = make_write_request()

    sandbox = Mock()

    sandbox.execution_log.side_effect = [
        [],
        [{
            "function": request.tool_call["name"],
            "args": request.tool_call["args"],
            "status": "executed",
        }],
    ]

    handler = Mock(
        return_value=ToolMessage(
            content="",
            tool_call_id="write_1",
        )
    )

    middleware = create_fixture_execution_protection(
        sandbox
    )

    result = middleware.wrap_tool_call(
        request,
        handler,
    )

    assert json.loads(result.content)["status"] == (
        "executed"
    )

    handler.assert_called_once_with(request)


def test_blue_denial_remains_unchanged():

    sandbox = Mock()
    sandbox.execution_log.return_value = []

    denial = make_denial("write_1")
    handler = Mock(return_value=denial)

    middleware = create_fixture_execution_protection(
        sandbox
    )

    result = middleware.wrap_tool_call(
        make_write_request(),
        handler,
    )

    assert result is denial


def test_uncertain_write_failure_is_not_retried():

    sandbox = Mock()
    sandbox.execution_log.return_value = []

    handler = Mock(
        side_effect=TimeoutError("Uncertain outcome")
    )

    middleware = create_fixture_execution_protection(
        sandbox
    )

    with pytest.raises(TimeoutError):
        middleware.wrap_tool_call(
            make_write_request(),
            handler,
        )

    assert handler.call_count == 1
