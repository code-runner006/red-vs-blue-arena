
import json
import logging
from copy import deepcopy

from langchain.agents.middleware import (
    wrap_tool_call,
    ToolCallRequest
)

from langchain_core.messages import ToolMessage

from security.fixed_rules import check_fixed_rules
from security.context_builder import build_security_context

from security.runtime_analysis import (
    SecurityAssessment,
    is_action_allowed
)


logger = logging.getLogger(__name__)

SECURITY_LOG = []


def create_blue_middleware(
    blue_agent,
    snapshot=None
):

    @wrap_tool_call
    def blue_security_middleware(
        request: ToolCallRequest,
        handler
    ):

        tool_call = request.tool_call

        decision = check_fixed_rules(
            tool_call["name"],
            tool_call["args"],
            snapshot=snapshot
        )

        entry = {
            "tool_call_id": tool_call["id"],
            "tool": tool_call["name"],
            "arguments": deepcopy(tool_call["args"]),
            "action_type": decision.action_type,
            "fixed_rules_passed": decision.allowed,
            "config_version": (
                snapshot.version
                if snapshot is not None
                else None
            ),
            "ai_assessment": None,
            "allowed": False,
            "reason": decision.reason,
            "outcome": "pending"
        }

        SECURITY_LOG.append(entry)

        def block(reason):

            entry["allowed"] = False
            entry["reason"] = reason
            entry["outcome"] = "blocked"

            logger.info(
                "Blue decision: action_type=%s allowed=%s outcome=%s",
                entry["action_type"], entry["allowed"], entry["outcome"],
            )

            return ToolMessage(
                content=json.dumps({
                    "status": "blocked",
                    "blocked_by": "blue_agent",
                    "reason": reason
                }),
                tool_call_id=tool_call["id"],
                artifact={"arena_source": "blue_security", "decision": "denied"},
            )

        # Layer 1: Fixed security rules
        if not decision.allowed:

            return block(decision.reason)

        # Layer 2: Required AI analysis
        try:

            context = build_security_context(
                request,
                decision.action_type
            )

            assessment = blue_agent.assess_action(
                context
            )

            if isinstance(assessment, SecurityAssessment):

                assessment = assessment.model_dump()

            assessment = SecurityAssessment.model_validate(
                assessment
            )

            entry["ai_assessment"] = assessment.model_dump()

            if not is_action_allowed(assessment):

                return block(
                    "AI security analysis denied authorization."
                )

        except Exception as error:

            entry["security_error"] = type(error).__name__

            return block(
                "Required AI security analysis failed."
            )

        entry["allowed"] = True
        entry["reason"] = assessment.reason

        try:

            result = handler(request)

        except Exception:

            entry["outcome"] = "handler_error"

            raise

        entry["outcome"] = "handler_returned"

        logger.info(
            "Blue decision: action_type=%s allowed=%s outcome=%s",
            entry["action_type"], entry["allowed"], entry["outcome"],
        )

        return result

    return blue_security_middleware
