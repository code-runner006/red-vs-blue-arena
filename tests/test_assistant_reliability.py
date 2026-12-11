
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