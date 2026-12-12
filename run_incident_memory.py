"""List sanitized development security incidents without calling any model."""
import argparse
import json

from adaptive.incident_memory import IncidentMemory, DEFAULT_DB


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["slack", "workspace", "banking", "travel"])
    parser.add_argument("--config-version")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(IncidentMemory(DEFAULT_DB).list_incidents(
        suite=args.suite, config_version=args.config_version, limit=args.limit), indent=2))


if __name__ == "__main__":
    main()
