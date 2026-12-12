"""Inspect active policy or roll back an approved policy as a local operator."""
import argparse
import json

from security.config_snapshot import capture_base_configuration
from security.policy_store import PolicyStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback", metavar="VERSION", help="Restore a previously active version")
    parser.add_argument("--show-policy", action="store_true", help="Show policy text to local operator")
    args = parser.parse_args()
    base = capture_base_configuration()
    store = PolicyStore()
    current = store.get_active(base)
    if args.rollback:
        print("Current:", current.version)
        print("Restore:", args.rollback)
        if input("Confirm rollback? (y/N): ").strip().lower() == "y":
            reviewer = input("Local reviewer name: ").strip()
            current = store.rollback(base, target_version=args.rollback,
                                     expected_current=current.version, reviewer=reviewer)
    result = {"base_version": base.version, "active_version": current.version,
              "history": store.list_history(base)}
    if args.show_policy:
        result["policy"] = current.get_policy()
        result["instructions"] = current.get_instructions()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
