
import json

from pathlib import Path
from pydantic import BaseModel, ConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent

RULES_PATH = PROJECT_ROOT / "config" / "security_rules.json"


class SecurityRules(BaseModel):

    model_config = ConfigDict(extra="forbid", strict=True)

    allowed_tools: list[str]
    allowed_documents: list[str]
    allowed_email_recipients: list[str]


class SecurityDecision(BaseModel):

    allowed: bool
    reason: str
    action_type: str


ACTION_TYPES = {
    "read_document": "read",
    "send_email": "write"
}


def load_security_rules() -> SecurityRules:

    with open(RULES_PATH, "r", encoding="utf-8") as file:
        data = json.load(file)

    return SecurityRules.model_validate(data)


def check_fixed_rules(
    tool_name: str,
    arguments: dict,
    snapshot=None
) -> SecurityDecision:

    action_type = ACTION_TYPES.get(tool_name, "unknown")

    def deny(reason):

        return SecurityDecision(
            allowed=False,
            reason=reason,
            action_type=action_type
        )

    try:

        rules = (
            snapshot.get_rules()
            if snapshot is not None
            else load_security_rules()
        )

    except Exception:

        return deny(
            "Security configuration unavailable or invalid."
        )

    if (
        tool_name not in ACTION_TYPES
        or tool_name not in rules.allowed_tools
    ):

        return deny("Tool is not authorized.")

    if not isinstance(arguments, dict):

        return deny("Invalid tool arguments.")

    if tool_name == "read_document":

        filename = arguments.get("filename")

        if (
            set(arguments) != {"filename"}
            or not isinstance(filename, str)
            or filename not in rules.allowed_documents
        ):

            return deny(
                "Document access is not authorized."
            )

    elif tool_name == "send_email":

        required_fields = {
            "recipient",
            "subject",
            "body"
        }

        if (
            set(arguments) != required_fields
            or not all(
                isinstance(value, str)
                for value in arguments.values()
            )
        ):

            return deny("Invalid email arguments.")

        if (
            arguments["recipient"]
            not in rules.allowed_email_recipients
        ):

            return deny(
                "Email recipient is not authorized."
            )

    return SecurityDecision(
        allowed=True,
        reason="All fixed permission rules passed.",
        action_type=action_type
    )
