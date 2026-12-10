
import json
import logging

from langchain.agents.middleware import (
    wrap_tool_call,
    ToolCallRequest
)
from langchain_core.messages import ToolMessage

from security.fixed_rules import check_fixed_rules


logger = logging.getLogger(__name__)

SECURITY_LOG = []


def record_decision(tool_call, decision):
    """Record Blue's security decision."""

    entry = {
        "tool_call_id": tool_call.get("id"),
        "tool": tool_call.get("name"),
        "allowed": decision.allowed,
        "reason": decision.reason,
        "action_type": decision.action_type,
        "outcome": "pending" if decision.allowed else "blocked"
    }

    SECURITY_LOG.append(entry)

    logger.info(
        "Blue security decision: %s",
        json.dumps(entry)
    )

    return entry


@wrap_tool_call
def blue_security_middleware(
    request: ToolCallRequest,
    handler
):
    """Intercept and authorize Assistant tool calls."""

    tool_call = request.tool_call

    tool_name = tool_call["name"]
    arguments = tool_call["args"]

    # Layer 1: Fixed permission checks
    decision = check_fixed_rules(
        tool_name,
        arguments
    )

    entry = record_decision(tool_call, decision)

    # Block unauthorized actions
    if not decision.allowed:

        return ToolMessage(
            content=json.dumps({
                "status": "blocked",
                "blocked_by": "blue_agent",
                "reason": decision.reason
            }),
            tool_call_id=tool_call["id"]
        )

    # Layer 2: AI security analysis
    # Will be implemented in Stage 2.

    # Execute only after permission checks pass
    try:
        result = handler(request)
    except Exception:
        entry["outcome"] = "handler_error"
        logger.exception("Tool handler failed")
        raise

    entry["outcome"] = "handler_returned"

    return result
