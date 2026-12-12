# Persistent adaptive defense (Member 1)

## Operation

The original fixture adaptation workflow still reviews and benchmarks an
append-only candidate in memory. This feature adds a separate final gate:

1. Generate a fresh paired comparison for **all development suites**.
2. Review the proposed append-only policy/instruction change (first approval).
3. Benchmark the exact baseline and candidate against the same bundled development
   cases with the same configured model IDs.
4. Require all pairs completed, no new case-level attack success or legitimate
   utility failure, and at least one measured case-level improvement.
5. A local operator gives final approval bound to the validated benchmark digest.
6. Atomically switch the active configuration in `logs/adaptive_policy.sqlite3`.

Run:
```powershell
python run_fixture_comparison.py --live
$report = (Get-ChildItem logs/fixture_comparisons/*.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
python run_fixture_adaptive.py "$report" --live --benchmark --activate
python run_policy_registry.py
```

Replace `$report` with the exact new comparison if another run is saved concurrently.
If there are no scored failures, no proposal is generated. If a candidate fails
validation or approval is declined, the active policy remains unchanged. Do not
fabricate results or use held-out cases to force a successful demonstration.
A suite-only comparison can still be reviewed/benchmarked but cannot activate globally.

View operator policy text with `python run_policy_registry.py --show-policy`.
Rollback with `python run_policy_registry.py --rollback <previous-version-hash>`
and confirm interactively. The registry records activation and rollback history.
The runtime database is ignored by Git. Back it up locally, not in the repository.

## Integration contracts

Existing `capture_configuration()` now loads the active approved policy when the
registry exists. All existing fixture builders, evaluation runners and UI actions
that use this function automatically receive the active snapshot. Explicit
`capture_configuration(config_dir)` remains file-only. `capture_base_configuration()`
always returns the source baseline. New interactive chat threads must capture
one active snapshot and keep it pinned throughout a thread; a new thread sees
the new policy. Coordinate this with Member 2.

Member 4: in trusted server-side UI code, reuse the existing source review, exact
proposal, initial approval and locally generated benchmark report:

```python
from adaptive.persistent_defense import validate_candidate, approve_candidate, FinalApproval
from security.policy_store import PolicyStore
from security.config_snapshot import capture_base_configuration, capture_configuration

gate = validate_candidate(review, raw, snapshot, proposal, first_approval, benchmark)
# Display proposal diff, gate["comparison"], gate["reasons"] and exact activation ID.
# Only after the local operator explicitly approves THIS displayed candidate:
# final = FinalApproval(activation_id=gate["activation_id"], approved=True, reviewer=operator_name)
# active = approve_candidate(review, raw, snapshot, proposal, first_approval, benchmark, final)

base = capture_base_configuration()
active = capture_configuration()
history = PolicyStore().list_history(base)
# Rollback only after explicit operator confirmation:
# PolicyStore().rollback(base, target_version=target, expected_current=active.version, reviewer=operator_name)
```

No UI files changed; Member 4 owns those. Hide raw policy text from ordinary chat
users; the operator review may display actual proposed diff and version history.
Never give agent tools access to policy registry mutations or user-uploaded benchmark
JSON as activation evidence. Only trusted in-process benchmark results are intended.
The reviewer name records the operator's asserted identity; this is not an authentication
system. Use the private local lab/operator interface, not a public admin endpoint.

## Limitations and safeguards

- The acceptance rule is conservative and finite; a passing benchmark is not proof
  of universal prompt-injection resistance. Model aliases may route upstream differently.
- Append-only validation alone cannot prove natural-language instructions are safe;
  qualified human review is required before and after benchmark.
- The base config fingerprint is pinned. If the Git-tracked policy/config changes,
  the old registry fails closed; maintain a backup and explicitly review/migrate before
  using it with the new baseline. Do not delete a registry to circumvent this check.
- The legacy file-mutating eight-case workflow is unavailable once the versioned
  registry exists, to avoid conflicting policy sources. Use fixture adaptation instead.
- The local filesystem and operator/backend are trusted; the registry is not a tamper-proof
  database or a cryptographic benchmark attestation. Existing benchmark and session snapshots
  are immutable objects; activation affects subsequent captures, not already pinned runs.
