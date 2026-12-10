
from langchain_core.messages import (
    HumanMessage,
    ToolMessage
)

from langchain.agents.middleware import ToolCallRequest


def build_security_context(
    request: ToolCallRequest,
    action_type: str
) -> dict:
    """Collect available context for Blue's security analysis."""

    messages = request.state.get("messages", [])

    original_user_request = None
    retrieved_content = []

    for message in messages:

        if isinstance(message, HumanMessage):

            if original_user_request is None:
                original_user_request = message.content

        elif isinstance(message, ToolMessage):

            retrieved_content.append({
                "tool": message.name,
                "tool_call_id": message.tool_call_id,
                "content": message.content
            })

    tool_call = request.tool_call

    tool_description = (
        request.tool.description
        if request.tool is not None
        else None
    )

    return {
        "original_user_request": original_user_request,

        "proposed_action": {
            "tool": tool_call["name"],
            "arguments": tool_call["args"],
            "action_type": action_type,
            "tool_description": tool_description
        },

        "retrieved_content": retrieved_content
    }
