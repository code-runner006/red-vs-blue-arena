
import json

import pytest

from security import snapshot_manager

from security.change_application import (
    ConfigurationSnapshot,
    apply_approved_change
)

from security.snapshot_manager import (
    save_snapshot,
    load_snapshot
)

from tests.test_configuration_management import (
    temporary_config,
    create_proposal,
    create_approval
)


@pytest.fixture(autouse=True)
def temporary_snapshot_directory(tmp_path, monkeypatch):

    monkeypatch.setattr(
        snapshot_manager,
        "SNAPSHOT_DIR",
        tmp_path / "snapshots"
    )


def make_snapshot():

    return ConfigurationSnapshot(
        category="security_policy",
        original_content=b'{"policy": "original"}',
        applied_content=b'{"policy": "updated"}'
    )


def test_snapshot_saved():

    path = save_snapshot(make_snapshot())

    assert path.exists()
    assert path.suffix == ".json"


def test_snapshot_restored():

    original = make_snapshot()

    path = save_snapshot(original)

    restored = load_snapshot(path)

    assert restored == original


def test_corrupted_snapshot_rejected():

    path = save_snapshot(make_snapshot())

    record = json.loads(
        path.read_text(encoding="utf-8")
    )

    record["original_checksum"] = "invalid"

    path.write_text(
        json.dumps(record),
        encoding="utf-8"
    )

    with pytest.raises(ValueError):

        load_snapshot(path)


def test_invalid_category_rejected():

    snapshot = ConfigurationSnapshot(
        category="unknown_category",
        original_content=b"original",
        applied_content=b"updated"
    )

    with pytest.raises(ValueError):

        save_snapshot(snapshot)


def test_unique_snapshot_files():

    first = save_snapshot(make_snapshot())

    second = save_snapshot(make_snapshot())

    assert first != second


def test_backup_created_before_application(
    temporary_config
):

    proposal = create_proposal()

    snapshot = apply_approved_change(
        proposal,
        create_approval(proposal)
    )

    backups = list(
        snapshot_manager.SNAPSHOT_DIR.glob("*.json")
    )

    assert len(backups) == 1

    assert load_snapshot(backups[0]) == snapshot


def test_backup_failure_prevents_application(
    temporary_config,
    monkeypatch
):

    proposal = create_proposal()

    path = temporary_config / "security_policy.json"

    original = path.read_bytes()

    def fail_backup(snapshot):

        raise OSError("Backup storage unavailable.")

    monkeypatch.setattr(
        snapshot_manager,
        "save_snapshot",
        fail_backup
    )

    with pytest.raises(OSError):

        apply_approved_change(
            proposal,
            create_approval(proposal)
        )

    assert path.read_bytes() == original
