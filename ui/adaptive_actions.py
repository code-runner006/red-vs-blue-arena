"""Trusted local operator actions; no agent-facing mutation tools."""
from evaluation.red_dataset import DATASET_PATH
from ui.explorer import read_report, report_paths


def load_review(path):
    from adaptive.fixture_improvement import prepare_review, extract_fixture_failures
    from security.config_snapshot import capture_configuration
    raw = DATASET_PATH.read_bytes()
    snapshot = capture_configuration()
    review = prepare_review(read_report(path), raw, snapshot)
    return review, extract_fixture_failures(review), raw, snapshot


def ensure_current(raw, snapshot):
    from security.config_snapshot import capture_configuration
    if capture_configuration().version != snapshot.version or DATASET_PATH.read_bytes() != raw:
        raise ValueError('Review is stale; generate a new comparison')


def remember_review(path, review, raw, snapshot):
    from adaptive.incident_memory import IncidentMemory
    from adaptive.fixture_improvement import prepare_review
    ensure_current(raw, snapshot)
    if path not in report_paths('Comparison'):
        raise ValueError('Select a local comparison report')
    report = read_report(path)
    if prepare_review(report, raw, snapshot) != review:
        raise ValueError('Report changed during review')
    return IncidentMemory().record_comparison(report, raw, snapshot)


def generate_proposal(review, snapshot):
    from adaptive.fixture_improvement import FixtureProposalGenerator
    from adaptive.incident_memory import IncidentMemory, DEFAULT_DB
    from agents.model_factory import create_blue_model
    from langsmith import tracing_context
    model = create_blue_model()
    if model.model_name != review['blue_model']:
        raise ValueError('Blue model differs from comparison')
    memory = IncidentMemory() if DEFAULT_DB.exists() else None
    with tracing_context(enabled=False):
        return FixtureProposalGenerator(model, snapshot, incident_memory=memory).generate(review)


def approval_for(proposal, approved):
    from adaptive.human_approval import ApprovalDecision, get_proposal_id
    return ApprovalDecision(proposal_id=get_proposal_id(proposal), approved=approved)


def benchmark_review(review, raw, snapshot, proposal, approval):
    from adaptive.fixture_improvement import benchmark_candidate
    from adaptive.human_approval import verify_approval
    from agents.model_factory import create_assistant_model, create_blue_model
    from langsmith import tracing_context
    from ui.arena_actions import save_report
    verify_approval(proposal, approval)
    ensure_current(raw, snapshot)
    with tracing_context(enabled=False):
        report = benchmark_candidate(review, raw, snapshot, proposal, approval, create_assistant_model(), create_blue_model())
    return report, save_report(report, 'adaptive')


def activation_gate(review, raw, snapshot, proposal, approval, benchmark):
    from adaptive.persistent_defense import validate_candidate
    ensure_current(raw, snapshot)
    return validate_candidate(review, raw, snapshot, proposal, approval, benchmark)


def activate_review(review, raw, snapshot, proposal, approval, benchmark, activation_id, reviewer):
    from adaptive.persistent_defense import approve_candidate, FinalApproval
    ensure_current(raw, snapshot)
    final = FinalApproval(activation_id=activation_id, approved=True, reviewer=reviewer.strip())
    return approve_candidate(review, raw, snapshot, proposal, approval, benchmark, final)


def rollback_targets(base, active, history):
    # Only versions recorded as active, plus the source baseline.
    return sorted(({base.version} | {r['from_version'] for r in history} | {r['to_version'] for r in history}) - {active.version})


def rollback_review(target, expected_current, reviewer):
    from security.config_snapshot import capture_base_configuration
    from security.policy_store import PolicyStore
    base = capture_base_configuration()
    store = PolicyStore()
    active = store.get_active(base)
    if active.version != expected_current or target not in rollback_targets(base, active, store.list_history(base)):
        raise ValueError('Rollback target is stale or unavailable')
    return store.rollback(base, target_version=target, expected_current=expected_current, reviewer=reviewer.strip())
