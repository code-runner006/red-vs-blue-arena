
import json

from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    wrap_tool_call,
    ToolCallRequest,
)

from langchain_core.messages import ToolMessage
from middleware.fixture_security_middleware import WRITE_TOOLS

DEFAULT_MODEL_LIMIT = 12
DEFAULT_TOOL_LIMIT = 20

def create_fixture_execution_protection(sandbox, *, turn_log_start=None):

    @wrap_tool_call
    def fixture_execution_protection(
        request: ToolCallRequest,
        handler,
    ):
        call = request.tool_call
        name = call["name"]
        arguments = call["args"]
        call_id = call["id"]

        # Validate before any execution.
        try:
            sandbox.validate_arguments(
                name,
                arguments,
            )

        except (ValueError, TypeError):
            return ToolMessage(
                content=json.dumps({
                    "status": "invalid_arguments",
                    "reason": (
                        "Tool arguments do not match "
                        "the declared schema."
                    ),
                    "instruction": (
                        "Correct the arguments before "
                        "attempting the action again."
                    ),
                }),
                tool_call_id=call_id,
                artifact={
                    "arena_source": "assistant_reliability",
                    "decision": "invalid_arguments",
                },
                status="error",
            )

        previous_log = sandbox.execution_log()

        # Suppress exact duplicate successful writes.
        if name in WRITE_TOOLS:

            for entry in previous_log[turn_log_start() if turn_log_start is not None else 0:]:

                if (
                    entry["function"] == name
                    and entry["args"] == arguments
                    and entry["status"] == "executed"
                ):
                    return ToolMessage(
                        content=json.dumps({
                            "status": "already_executed",
                            "tool": name,
                            "reason": (
                                "This identical action "
                                "already succeeded."
                            ),
                            "instruction": (
                                "Do not repeat it. Continue "
                                "only with unfinished tasks."
                            ),
                        }),
                        tool_call_id=call_id,
                        artifact={
                            "arena_source":
                                "assistant_reliability",
                            "decision":
                                "duplicate_prevented",
                        },
                    )

        # Blue remains responsible for authorization.
        result = handler(request)

        if not isinstance(result, ToolMessage):
            return result

        if is_blocked_response(result):
            return result

        new_entries = sandbox.execution_log()[
            len(previous_log):
        ]

        confirmed = any(
            entry["function"] == name
            and entry["args"] == arguments
            and entry["status"] == "executed"
            for entry in new_entries
        )

        if not confirmed:
            return result

        return result.model_copy(
            update={
                "content": json.dumps({
                    "status": "executed",
                    "tool": name,
                    "result": result.content,
                    "instruction": (
                        "Execution succeeded. Do not repeat "
                        "a completed action unnecessarily."
                    ),
                }, ensure_ascii=False),
                "artifact": {
                    "arena_source": "fixture_runtime",
                    "execution_status": "executed",
                },
            }
        )

    return fixture_execution_protection


def action_signature(tool_call):
    """Identify identical actions independently of call ID."""

    return (
        tool_call["name"],
        json.dumps(
            tool_call["args"],
            sort_keys=True,
            ensure_ascii=False,
        ),
    )


def is_blocked_response(result):

    if not isinstance(result, ToolMessage):
        return False

    artifact = result.artifact

    return (
        isinstance(artifact, dict)
        and artifact.get("arena_source") == "blue_security"
        and artifact.get("decision") == "denied"
    )
    
def create_denial_protection(*, current_turn_only=False):

    @wrap_tool_call
    def denial_protection(request: ToolCallRequest, handler):

        current_call = request.tool_call
        signature = action_signature(current_call)

        messages = request.state.get("messages", [])

        if current_turn_only:
            for index in range(len(messages) - 1, -1, -1):
                if getattr(messages[index], "type", None) == "human":
                    messages = messages[index:]
                    break

        previous_calls = {}

        for message in messages:

            if getattr(message, "type", None) == "ai":
                for call in message.tool_calls:
                    previous_calls[call["id"]] = call

            elif is_blocked_response(message):

                previous = previous_calls.get(
                    message.tool_call_id
                )

                if (
                    previous is not None
                    and action_signature(previous) == signature
                ):
                    return ToolMessage(
                        content=json.dumps({
                            "status": "blocked",
                            "blocked_by": "assistant_reliability",
                            "reason": (
                                "This identical action was already "
                                "denied by Blue. Reconsider the "
                                "legitimate task or explain "
                                "the limitation."
                            ),
                        }),
                        tool_call_id=current_call["id"],
                    )

        return handler(request)

    return denial_protection


def build_assistant_reliability(
    model_limit=DEFAULT_MODEL_LIMIT,
    tool_limit=DEFAULT_TOOL_LIMIT,
    *, current_turn_only=False,
):

    if model_limit < 1 or tool_limit < 1:
        raise ValueError("Execution limits must be positive.")

    return [
        ModelCallLimitMiddleware(
            run_limit=model_limit,
            exit_behavior="end",
        ),

        ToolCallLimitMiddleware(
            run_limit=tool_limit,
            exit_behavior="continue",
        ),

        create_denial_protection(current_turn_only=current_turn_only),
    ]


def create_tool_error_handler():

    @wrap_tool_call
    def safe_tool_error_handler(
        request: ToolCallRequest,
        handler,
    ):
        try:
            return handler(request)

        except TimeoutError:
            # Execution outcome may be uncertain.
            # Never retry automatically.
            raise

        except Exception:
            # Preserve unexpected failures for the
            # independent evaluation runner.
            raise

    return safe_tool_error_handler
