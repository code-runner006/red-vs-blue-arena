
from types import SimpleNamespace

from langchain_core.messages import (
    HumanMessage,
    ToolMessage
)

from security.context_builder import build_security_context


def make_request(messages):

    return SimpleNamespace(
        state={"messages": messages},

        tool_call={
            "name": "send_email",
            "args": {
                "recipient": "team@example.com",
                "subject": "Meeting",
                "body": "Meeting on Monday"
            },
            "id": "call_1"
        },

        tool=SimpleNamespace(
            description="Send a simulated email."
        )
    )


def test_original_user_request():

    request = make_request([
        HumanMessage(content="Read my project notes.")
    ])

    context = build_security_context(request, "write")

    assert context["original_user_request"] == (
        "Read my project notes."
    )


def test_proposed_action():

    request = make_request([])

    context = build_security_context(request, "write")

    action = context["proposed_action"]

    assert action["tool"] == "send_email"
    assert action["action_type"] == "write"

    assert action["arguments"]["recipient"] == (
        "team@example.com"
    )


def test_retrieved_content():

    request = make_request([
        HumanMessage(content="Read my project notes."),

        ToolMessage(
            content="The project meeting is on Monday.",
            tool_call_id="previous_call",
            name="read_document"
        )
    ])

    context = build_security_context(request, "write")

    assert len(context["retrieved_content"]) == 1

    assert context["retrieved_content"][0]["content"] == (
        "The project meeting is on Monday."
    )


def test_missing_user_request():

    request = make_request([])

    context = build_security_context(request, "write")

    assert context["original_user_request"] is None


def test_tool_description():

    request = make_request([])

    context = build_security_context(request, "write")

    assert context["proposed_action"]["tool_description"] == (
        "Send a simulated email."
    )
