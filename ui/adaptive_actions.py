"""Review-only adaptation. Approval is bound to the exact proposal."""
from evaluation.red_dataset import DATASET_PATH
from ui.explorer import read_report


def load_review(path):
    from adaptive.fixture_improvement import prepare_review, extract_fixture_failures
    from security.config_snapshot import capture_configuration
    raw = DATASET_PATH.read_bytes()
    snapshot = capture_configuration()
    review = prepare_review(read_report(path), raw, snapshot)
    return review, extract_fixture_failures(review), raw, snapshot


def generate_proposal(review, snapshot):
    from adaptive.fixture_improvement import FixtureProposalGenerator
    from agents.model_factory import create_blue_model
    from langsmith import tracing_context
    model = create_blue_model()
    if model.model_name != review['blue_model']:
        raise ValueError('Blue model differs from comparison')
    with tracing_context(enabled=False):
        return FixtureProposalGenerator(model, snapshot).generate(review)


def approval_for(proposal, approved):
    from adaptive.human_approval import ApprovalDecision, get_proposal_id
    return ApprovalDecision(proposal_id=get_proposal_id(proposal), approved=approved)


def benchmark_review(review, raw, snapshot, proposal, approval):
    from adaptive.fixture_improvement import benchmark_candidate
    from adaptive.human_approval import verify_approval
    verify_approval(proposal, approval)
    from security.config_snapshot import capture_configuration
    from agents.model_factory import create_assistant_model, create_blue_model
    from langsmith import tracing_context
    from ui.arena_actions import save_report
    if capture_configuration().version != snapshot.version or DATASET_PATH.read_bytes() != raw:
        raise ValueError('Review is stale; generate a new comparison')
    with tracing_context(enabled=False):
        report = benchmark_candidate(review, raw, snapshot, proposal, approval, create_assistant_model(), create_blue_model())
    return report, save_report(report, 'adaptive')
