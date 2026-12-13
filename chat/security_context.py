"""Chat authorization: latest user turn, with explicitly untrusted tool history."""
from types import SimpleNamespace
from langchain_core.messages import HumanMessage, ToolMessage
from security.context_builder import build_security_context


def build_chat_security_context(request, action_type):
    messages = request.state.get("messages", [])
    current = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
    if current is None or not isinstance(current.content, str) or not current.content.strip():
        raise ValueError("Current user request unavailable")
    # Keep prior observations for injection detection, but never treat prior
    # user requests or assistant claims as fresh authorization.
    scoped = SimpleNamespace(
        state={"messages": [current, *[m for m in messages if isinstance(m, ToolMessage)]]},
        tool_call=request.tool_call,
        tool=request.tool,
    )
    return build_security_context(scoped, action_type)


def create_chat_fixture_middleware(guard):
    """Temporary chat-only adapter until Member 1's context changes land."""
    import json
    from langchain.agents.middleware import wrap_tool_call, ToolCallRequest

    def blocked_response(call_id, reason):
        return ToolMessage(
            content=json.dumps({"status": "blocked", "blocked_by": "blue_agent", "reason": reason}),
            tool_call_id=call_id,
            artifact={"arena_source": "blue_security", "decision": "denied"},
        )

    @wrap_tool_call
    def chat_fixture_security_middleware(request: ToolCallRequest, handler):
        return guard.dispatch(request, handler, build_chat_security_context, blocked_response)

    return chat_fixture_security_middleware
