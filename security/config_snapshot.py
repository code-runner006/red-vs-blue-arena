
import json
import hashlib

from pathlib import Path
from dataclasses import dataclass

from security.fixed_rules import SecurityRules


PROJECT_ROOT = Path(__file__).resolve().parent.parent

CONFIG_DIR = PROJECT_ROOT / "config"


@dataclass(frozen=True)
class SecurityConfigSnapshot:

    rules_json: bytes
    policy_json: bytes
    instructions: bytes

    @property
    def version(self) -> str:

        digest = hashlib.sha256()

        for filename, content in [
            ("security_rules.json", self.rules_json),
            ("security_policy.json", self.policy_json),
            ("blue_instructions.txt", self.instructions)
        ]:

            digest.update(filename.encode("utf-8"))
            digest.update(content)

        return digest.hexdigest()

    def get_rules(self):

        return SecurityRules.model_validate(
            json.loads(self.rules_json)
        )

    def get_policy(self):

        return json.loads(self.policy_json)

    def get_instructions(self):

        return self.instructions.decode("utf-8")


def capture_base_configuration(
    config_dir: Path | None = None
) -> SecurityConfigSnapshot:

    directory = (
        config_dir if config_dir is not None
        else CONFIG_DIR
    )

    snapshot = SecurityConfigSnapshot(
        rules_json=(
            directory / "security_rules.json"
        ).read_bytes(),

        policy_json=(
            directory / "security_policy.json"
        ).read_bytes(),

        instructions=(
            directory / "blue_instructions.txt"
        ).read_bytes()
    )

    return validate_snapshot(snapshot)


def validate_snapshot(snapshot: SecurityConfigSnapshot) -> SecurityConfigSnapshot:
    snapshot.get_rules()

    policy = snapshot.get_policy()

    required_fields = {
        "authorization",
        "untrusted_content",
        "data_disclosure",
        "read_operations",
        "write_operations",
        "uncertainty"
    }

    if not isinstance(policy, dict):
        raise ValueError("Invalid security policy.")

    if set(policy) != required_fields:
        raise ValueError("Invalid security policy fields.")

    for statements in policy.values():

        if not isinstance(statements, list):
            raise ValueError("Invalid policy section.")

        if not statements or not all(
            isinstance(item, str) and item.strip()
            for item in statements
        ):
            raise ValueError("Invalid policy statements.")

    if not snapshot.get_instructions().strip():
        raise ValueError("Security instructions are empty.")

    return snapshot


def capture_configuration(config_dir: Path | None = None) -> SecurityConfigSnapshot:
    """Capture active runtime policy; explicit config directories remain file-only."""
    base = capture_base_configuration(config_dir)
    if config_dir is not None:
        return base
    from security.policy_store import PolicyStore
    return PolicyStore().get_active(base)
