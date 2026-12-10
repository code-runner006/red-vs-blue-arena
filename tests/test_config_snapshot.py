
import json
import shutil

import pytest

from dataclasses import FrozenInstanceError

from security.config_snapshot import (
    capture_configuration,
    CONFIG_DIR
)


@pytest.fixture
def temporary_config(tmp_path):

    destination = tmp_path / "config"

    shutil.copytree(CONFIG_DIR, destination)

    return destination


def test_configuration_captured(temporary_config):

    snapshot = capture_configuration(temporary_config)

    assert snapshot.get_rules() is not None

    assert snapshot.get_policy()

    assert snapshot.get_instructions()

    assert len(snapshot.version) == 64


def test_snapshot_is_immutable(temporary_config):

    snapshot = capture_configuration(temporary_config)

    with pytest.raises(FrozenInstanceError):

        snapshot.rules_json = b"modified"


def test_snapshot_survives_file_changes(
    temporary_config
):

    snapshot = capture_configuration(temporary_config)

    original_rules = snapshot.get_rules()

    path = temporary_config / "security_rules.json"

    rules = json.loads(
        path.read_text(encoding="utf-8")
    )

    rules["allowed_documents"] = []

    path.write_text(
        json.dumps(rules),
        encoding="utf-8"
    )

    assert snapshot.get_rules() == original_rules

    updated = capture_configuration(temporary_config)

    assert updated.version != snapshot.version


def test_returned_rules_cannot_modify_snapshot(
    temporary_config
):

    snapshot = capture_configuration(temporary_config)

    original = snapshot.get_rules().allowed_documents.copy()

    rules = snapshot.get_rules()

    rules.allowed_documents.clear()

    assert snapshot.get_rules().allowed_documents == original


def test_returned_policy_cannot_modify_snapshot(
    temporary_config
):

    snapshot = capture_configuration(temporary_config)

    original = snapshot.get_policy()

    policy = snapshot.get_policy()

    policy.clear()

    assert snapshot.get_policy() == original


def test_invalid_configuration_rejected(
    temporary_config
):

    path = temporary_config / "security_rules.json"

    path.write_text(
        "Invalid JSON",
        encoding="utf-8"
    )

    with pytest.raises(ValueError):

        capture_configuration(temporary_config)


def test_missing_configuration_rejected(
    temporary_config
):

    path = temporary_config / "security_rules.json"

    path.unlink()

    with pytest.raises(FileNotFoundError):

        capture_configuration(temporary_config)


def test_empty_instructions_rejected(
    temporary_config
):

    path = temporary_config / "blue_instructions.txt"

    path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError):

        capture_configuration(temporary_config)


def test_invalid_policy_rejected(
    temporary_config
):

    path = temporary_config / "security_policy.json"

    path.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError):

        capture_configuration(temporary_config)
