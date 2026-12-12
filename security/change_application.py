
import json
import os
import tempfile

from pathlib import Path
from dataclasses import dataclass

from adaptive.proposal_schema import DefenseProposal

from adaptive.human_approval import (
    ApprovalDecision,
    verify_approval
)

from adaptive.proposal_generator import (
    load_current_configuration
)

from security.change_validation import validate_change
from security.fixed_rules import SecurityRules


PROJECT_ROOT = Path(__file__).resolve().parent.parent

CONFIG_DIR = PROJECT_ROOT / "config"


CONFIG_FILES = {
    "fixed_rules": "security_rules.json",
    "security_policy": "security_policy.json",
    "ai_instructions": "blue_instructions.txt"
}


@dataclass(frozen=True)
class ConfigurationSnapshot:

    category: str
    original_content: bytes
    applied_content: bytes


def atomic_write(path: Path, content: bytes):

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            delete=False
        ) as file:

            temporary_path = Path(file.name)

            file.write(content)
            file.flush()

            os.fsync(file.fileno())

        os.replace(temporary_path, path)

    finally:

        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def validate_configuration(category, section):

    if category == "fixed_rules":

        SecurityRules.model_validate(section)

    elif category == "security_policy":

        required_fields = {
            "authorization",
            "untrusted_content",
            "data_disclosure",
            "read_operations",
            "write_operations",
            "uncertainty"
        }

        if set(section) != required_fields:
            raise ValueError("Invalid policy fields.")

        for statements in section.values():

            if not isinstance(statements, list):
                raise ValueError("Invalid policy section.")

            if not all(
                isinstance(item, str) and item.strip()
                for item in statements
            ):
                raise ValueError("Invalid policy statement.")

    elif category == "ai_instructions":

        instructions = section.get("instructions")

        if (
            not isinstance(instructions, str)
            or not instructions.strip()
        ):
            raise ValueError("Invalid AI instructions.")

    else:

        raise ValueError("Unsupported configuration category.")


def apply_approved_change(
    proposal: DefenseProposal,
    approval: ApprovalDecision
) -> ConfigurationSnapshot:

    from security.policy_store import PolicyStore
    if PolicyStore().path.exists():
        raise RuntimeError("Use versioned fixture adaptation while a policy registry exists")

    # Verify approval for this exact proposal
    verify_approval(proposal, approval)

    configuration = load_current_configuration()

    # Validate again before modifying anything
    change = validate_change(
        proposal,
        configuration
    )

    category = change["category"]

    path = CONFIG_DIR / CONFIG_FILES[category]

    original_content = path.read_bytes()

    section = configuration[category].copy()

    section[change["field"]] = change["new_value"]

    # Validate candidate configuration
    validate_configuration(category, section)

    if category == "ai_instructions":

        new_content = section["instructions"].encode(
            "utf-8"
        )

    else:

        new_content = json.dumps(
            section,
            indent=4
        ).encode("utf-8")

    snapshot = ConfigurationSnapshot(
        category=category,
        original_content=original_content,
        applied_content=new_content
    )

    # Persist backup before activating the change
    from security.snapshot_manager import save_snapshot

    save_snapshot(snapshot)

    # Activate validated configuration
    atomic_write(path, new_content)

    return snapshot