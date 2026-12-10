
from security.change_application import (
    ConfigurationSnapshot,
    CONFIG_FILES,
    atomic_write
)

from security import change_application


def rollback_configuration(
    snapshot: ConfigurationSnapshot
):

    path = (
        change_application.CONFIG_DIR
        / CONFIG_FILES[snapshot.category]
    )

    current_content = path.read_bytes()

    if current_content != snapshot.applied_content:

        raise RuntimeError(
            "Configuration changed unexpectedly. "
            "Automatic rollback stopped to avoid "
            "overwriting unrelated changes."
        )

    atomic_write(
        path,
        snapshot.original_content
    )

    if path.read_bytes() != snapshot.original_content:

        raise RuntimeError(
            "Configuration restoration failed."
        )

    return True
