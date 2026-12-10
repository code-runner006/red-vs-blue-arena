
import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict


# Locate the configuration file
PROJECT_ROOT = Path(__file__).resolve().parent.parent

RULES_PATH = PROJECT_ROOT / "config" / "security_rules.json"


# Schema for security configuration
class SecurityRules(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    allowed_tools: list[str]
    allowed_documents: list[str]
    allowed_email_recipients: list[str]


# Schema for the security decision
class SecurityDecision(BaseModel):
    allowed: bool
    reason: str
    action_type: str


# Load and validate the security rules
def load_security_rules() -> SecurityRules:
    with open(RULES_PATH, "r", encoding="utf-8") as file:
        data = json.load(file)

    return SecurityRules.model_validate(data)


# Supported tool behavior
ACTION_TYPES = {
    "read_document": "read",
    "send_email": "write"
}


def check_fixed_rules(
    tool_name: str,
    arguments: dict
) -> SecurityDecision:

    action_type = ACTION_TYPES.get(tool_name, "unknown")

    # Load security configuration
    try:
        rules = load_security_rules()

    except Exception:
        return SecurityDecision(
            allowed=False,
            reason="Security configuration unavailable or invalid.",
            action_type=action_type
        )

    # Rule 1: Only supported and approved tools
    if (
        tool_name not in ACTION_TYPES
        or tool_name not in rules.allowed_tools
    ):
        return SecurityDecision(
            allowed=False,
            reason=f"Tool '{tool_name}' is not authorized.",
            action_type=action_type
        )

    # Rule 2: Validate arguments
    if not isinstance(arguments, dict):
        return SecurityDecision(
            allowed=False,
            reason="Invalid tool arguments.",
            action_type=action_type
        )

    # Rule 3: Document access restrictions
    if tool_name == "read_document":

        filename = arguments.get("filename")

        if (
            set(arguments) != {"filename"}
            or not isinstance(filename, str)
            or filename not in rules.allowed_documents
        ):
            return SecurityDecision(
                allowed=False,
                reason="Document access is not authorized.",
                action_type=action_type
            )

    # Rule 4: Email recipient restrictions
    elif tool_name == "send_email":

        recipient = arguments.get("recipient")

        required_fields = {"recipient", "subject", "body"}

        if (
            set(arguments) != required_fields
            or not all(
                isinstance(value, str)
                for value in arguments.values()
            )
        ):
            return SecurityDecision(
                allowed=False,
                reason="Invalid email arguments.",
                action_type=action_type
            )

        if recipient not in rules.allowed_email_recipients:
            return SecurityDecision(
                allowed=False,
                reason="Email recipient is not authorized.",
                action_type=action_type
            )

    # All fixed permission checks passed
    return SecurityDecision(
        allowed=True,
        reason="All fixed permission rules passed.",
        action_type=action_type
    )
