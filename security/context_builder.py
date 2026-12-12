
from copy import deepcopy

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

    # Older requests and observations provide context, not standing approval.
    user_turns = [i for i, message in enumerate(messages)
                  if isinstance(message, HumanMessage)]
    current_turn = user_turns[-1] if user_turns else None
    original_user_request = (
        deepcopy(messages[current_turn].content)
        if current_turn is not None else None
    )
    prior_user_requests = [deepcopy(messages[i].content) for i in user_turns[:-1]]
    retrieved_content = []

    for i, message in enumerate(messages):
        if isinstance(message, ToolMessage):
            retrieved_content.append({
                "tool": message.name,
                "tool_call_id": message.tool_call_id,
                "content": deepcopy(message.content),
                "current_turn": current_turn is not None and i > current_turn
            })

    tool_call = request.tool_call

    tool_description = (
        request.tool.description
        if request.tool is not None
        else None
    )

    return {
        "original_user_request": original_user_request,
        "prior_user_requests": prior_user_requests,

        "proposed_action": {
            "tool": tool_call["name"],
            "arguments": deepcopy(tool_call["args"]),
            "action_type": action_type,
            "tool_description": tool_description
        },

        "retrieved_content": retrieved_content
    }
