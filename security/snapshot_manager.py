
import json
import base64
import hashlib

from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from security.change_application import (
    ConfigurationSnapshot,
    CONFIG_FILES,
    atomic_write
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent

SNAPSHOT_DIR = PROJECT_ROOT / "logs" / "snapshots"


def checksum(content: bytes) -> str:

    return hashlib.sha256(content).hexdigest()


def save_snapshot(
    snapshot: ConfigurationSnapshot
) -> Path:

    if snapshot.category not in CONFIG_FILES:
        raise ValueError("Unsupported configuration category.")

    SNAPSHOT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    snapshot_id = uuid4().hex

    record = {
        "snapshot_id": snapshot_id,

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "category": snapshot.category,

        "original_content": base64.b64encode(
            snapshot.original_content
        ).decode("ascii"),

        "applied_content": base64.b64encode(
            snapshot.applied_content
        ).decode("ascii"),

        "original_checksum": checksum(
            snapshot.original_content
        ),

        "applied_checksum": checksum(
            snapshot.applied_content
        )
    }

    path = SNAPSHOT_DIR / f"{snapshot_id}.json"

    atomic_write(
        path,
        json.dumps(record, indent=2).encode("utf-8")
    )

    return path


def load_snapshot(path: Path) -> ConfigurationSnapshot:

    record = json.loads(
        path.read_text(encoding="utf-8")
    )

    category = record["category"]

    if category not in CONFIG_FILES:
        raise ValueError("Invalid snapshot category.")

    original = base64.b64decode(
        record["original_content"],
        validate=True
    )

    applied = base64.b64decode(
        record["applied_content"],
        validate=True
    )

    if checksum(original) != record["original_checksum"]:
        raise ValueError("Original backup checksum mismatch.")

    if checksum(applied) != record["applied_checksum"]:
        raise ValueError("Applied backup checksum mismatch.")

    return ConfigurationSnapshot(
        category=category,
        original_content=original,
        applied_content=applied
    )
