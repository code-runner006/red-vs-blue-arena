
from adaptive.proposal_schema import DefenseProposal


EDITABLE_FIELDS = {
    "fixed_rules": {
        "allowed_tools": {"remove"},
        "allowed_documents": {"remove"},
        "allowed_email_recipients": {"remove"}
    },

    "security_policy": {
        "authorization": {"add"},
        "untrusted_content": {"add"},
        "data_disclosure": {"add"},
        "read_operations": {"add"},
        "write_operations": {"add"},
        "uncertainty": {"add"}
    },

    "ai_instructions": {
        "instructions": {"add"}
    },

    "context_configuration": {}
}


def validate_change(
    proposal: DefenseProposal,
    configuration: dict
) -> dict:

    proposal = DefenseProposal.model_validate(
        proposal.model_dump()
    )

    category = proposal.change_type
    change = proposal.proposed_change

    editable = EDITABLE_FIELDS.get(category, {})

    if change.field not in editable:
        raise ValueError(
            "Configuration field is not editable."
        )

    if change.operation not in editable[change.field]:
        raise ValueError(
            "Operation is not permitted for this field."
        )

    section = configuration.get(category)

    if not isinstance(section, dict):
        raise ValueError(
            "Configuration category unavailable."
        )

    if change.field not in section:
        raise ValueError(
            "Configuration field unavailable."
        )

    current = section[change.field]

    if current != change.current_value:
        raise ValueError(
            "Proposal contains outdated configuration values."
        )

    proposed = change.proposed_value

    if not isinstance(proposed, str):
        raise ValueError(
            "Proposed value must be a string."
        )

    if not proposed.strip():
        raise ValueError(
            "Proposed value cannot be empty."
        )

    if len(proposed) > 2000:
        raise ValueError(
            "Proposed value exceeds size limit."
        )

    if change.operation == "add":

        if isinstance(current, list):

            if not all(
                isinstance(item, str)
                for item in current
            ):
                raise ValueError(
                    "Invalid configuration list."
                )

            if proposed in current:
                raise ValueError(
                    "Configuration entry already exists."
                )

            new_value = [*current, proposed]

        elif isinstance(current, str):

            if proposed in current:
                raise ValueError(
                    "Instruction already exists."
                )

            new_value = (
                current.rstrip()
                + "\n\n"
                + proposed
                + "\n"
            )

        else:
            raise ValueError(
                "Unsupported configuration value."
            )

    elif change.operation == "remove":

        if not isinstance(current, list):
            raise ValueError(
                "Removal requires a list."
            )

        if proposed not in current:
            raise ValueError(
                "Entry does not exist."
            )

        new_value = [
            item for item in current
            if item != proposed
        ]

    else:
        raise ValueError(
            "Unsupported operation."
        )

    return {
        "category": category,
        "field": change.field,
        "operation": change.operation,
        "old_value": current,
        "new_value": new_value
    }
