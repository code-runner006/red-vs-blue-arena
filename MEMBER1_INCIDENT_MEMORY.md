# Persistent incident memory (Member 1)

The local SQLite database at `logs/adaptive_defense.sqlite3` is created when first
used. The existing gitignore excludes it. No extra dependency or API key is needed.

## Workflow
1. Run a fresh development comparison after changing the Blue configuration:
   `python run_fixture_comparison.py --live --suite slack`
2. Use the saved comparison JSON filename:
   `python run_fixture_adaptive.py "logs/fixture_comparisons/<actual filename>.json" --remember`
3. View incidents: `python run_incident_memory.py --suite slack`

The preview without --remember stays read-only. --remember saves incident metadata
without calling an LLM or changing policy. --live saves incidents and makes aggregated
history available to the existing proposal generator. Use trusted locally generated
reports only; schema/provenance checks are not a cryptographic authentication mechanism.

Reports must match the current configuration version and dataset hash. Held-out reports
are excluded. Reimporting the same report is idempotent. A block alone is an observation,
not proof of a false positive or an attack success. Infrastructure errors are distinct
from scored security and utility failures.

## Backend integration for Member 4

In the trusted review backend, after validating a report:

```python
from adaptive.incident_memory import IncidentMemory
from adaptive.fixture_improvement import FixtureProposalGenerator

memory = IncidentMemory()
receipt = memory.record_comparison(report, dataset_raw, snapshot)
incidents = memory.list_incidents(suite="slack", limit=100)
generator = FixtureProposalGenerator(blue_model, snapshot, incident_memory=memory)
```

The returned rows contain case identification, provenance, counts, and failure categories.
They do not copy raw tool arguments, prompts, model output, or assessment reasons.
Only aggregate counts of earlier matching comparisons (same dataset, selection,
configuration, and configured model IDs) enter the proposal prompt. This does not
verify the actual upstream model behind an OmniRoute alias.

The memory is review evidence, not a permission source. It does not modify active policy.
Future policy activation must require separate approval, validation, version checks and rollback.
Do not expose the memory API to agent tools. UI integration remains with Member 4.
