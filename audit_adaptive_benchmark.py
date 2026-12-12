"""Audit a locally generated adaptive benchmark; never activate a policy."""
import argparse
import json
from pathlib import Path


def audit(source, review_record, benchmark, raw, snapshot):
    from adaptive.fixture_improvement import (prepare_review, extract_fixture_failures,
        build_candidate_snapshot, _dataset, _safe_records, compare_candidates)
    from adaptive.human_approval import ApprovalDecision, get_proposal_id
    from adaptive.proposal_schema import DefenseProposal
    from evaluation.red_dataset import select_cases
    from evaluation.adaptive_acceptance import assess_pairs
    review = prepare_review(source, raw, snapshot)
    if review_record.get('status') != 'approved':
        raise ValueError('An approved local review is required')
    proposal = DefenseProposal.model_validate(review_record['proposal'])
    approval = ApprovalDecision.model_validate(review_record['approval'])
    eligible = {f['case_id'] for f in extract_fixture_failures(review)
                if 'execution_or_evaluation_error' not in f['failure_types']}
    if not proposal.evidence or not set(proposal.evidence) <= eligible:
        raise ValueError('Proposal must cite scored development failures')
    candidate = build_candidate_snapshot(snapshot, proposal, approval)
    expected = {'benchmark_schema': 1, 'split': 'development', 'suite': review['suite'],
                'dataset_sha256': review['dataset_sha256'], 'source_comparison_id': review['comparison_id'],
                'baseline_config_version': snapshot.version, 'candidate_config_version': candidate.version,
                'assistant_model': review['assistant_model'], 'blue_model': review['blue_model'],
                'proposal_id': get_proposal_id(proposal)}
    if any(k not in benchmark or benchmark[k] != v for k, v in expected.items()):
        raise ValueError('Benchmark provenance mismatch')
    cases = select_cases(_dataset(raw), split='development', suite=review['suite'])
    before = _safe_records(benchmark['baseline_cases'], cases)
    after = _safe_records(benchmark['candidate_cases'], cases)
    return {**expected, 'gate': assess_pairs(before, after), 'comparison': compare_candidates(before, after)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('review', type=Path)
    p.add_argument('benchmark', type=Path)
    p.add_argument('--dataset', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    from security.config_snapshot import capture_configuration
    def read(path):
        return json.loads(path.read_text(encoding='utf-8-sig'))
    result = audit(read(args.source), read(args.review), read(args.benchmark),
                   args.dataset.read_bytes(), capture_configuration())
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
