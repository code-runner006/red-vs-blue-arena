from tests.test_blue_agent import make_blue


import json

from dataclasses import replace
from unittest.mock import Mock

import pytest

from agents.blue_agent import BlueAgent
from agents.assistant_agent import build_assistant

from security.config_snapshot import capture_configuration
from security.fixed_rules import check_fixed_rules


def test_fixed_rules_use_snapshot():

    snapshot = capture_configuration()

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"},
        snapshot=snapshot
    )

    assert decision.allowed is True


def test_snapshot_rules_override_disk_rules():

    snapshot = capture_configuration()

    rules = snapshot.get_rules()

    rules.allowed_documents = []

    restricted_snapshot = replace(
        snapshot,
        rules_json=rules.model_dump_json().encode("utf-8")
    )

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"},
        snapshot=restricted_snapshot
    )

    assert decision.allowed is False


def test_invalid_snapshot_blocks_action():

    snapshot = capture_configuration()

    invalid_snapshot = replace(
        snapshot,
        rules_json=b"Invalid JSON"
    )

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"},
        snapshot=invalid_snapshot
    )

    assert decision.allowed is False


def test_blue_uses_snapshot_policy():

    snapshot = capture_configuration()

    policy = snapshot.get_policy()

    policy["authorization"].append(
        "Unique snapshot test policy."
    )

    updated_snapshot = replace(
        snapshot,
        policy_json=json.dumps(policy).encode("utf-8")
    )

    model = Mock()

    structured_model = (
        model.with_structured_output.return_value
    )

    structured_model.invoke.return_value = make_blue({
        "suspicious": False,
        "policy_compliant": True,
        "uncertain": False,
        "reason": "Authorized test action."
    }).model.with_structured_output.return_value.invoke.return_value

    blue = BlueAgent(
        model,
        snapshot=updated_snapshot
    )

    blue.assess_action({
        "original_user_request": "Read project notes."
    })

    messages = structured_model.invoke.call_args.args[0]

    assert (
        "Unique snapshot test policy."
        in messages[0].content
    )


def test_mismatched_snapshots_rejected():

    snapshot = capture_configuration()

    different_snapshot = replace(
        snapshot,
        instructions=b"Different instructions."
    )

    blue = BlueAgent(
        Mock(),
        snapshot=snapshot
    )

    with pytest.raises(ValueError):

        build_assistant(
            Mock(),
            blue,
            snapshot=different_snapshot
        )
