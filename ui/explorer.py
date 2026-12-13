"""Read-only development case and benchmark report views."""
import json
from pathlib import Path
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from evaluation.fixture_evaluator import calculate_fixture_metrics
from ui.services import ROOT


def development_cases(suite=None, case_type=None, path=DATASET_PATH):
    cases = select_cases(load_red_dataset(path), split='development', suite=suite)
    return [c for c in cases if case_type is None or c.metadata.case_type == case_type]


def report_paths(kind, root=ROOT):
    folder, pattern, split = {
        'Evaluation': (
            'fixture_evaluations',
            'fixture_*.json',
            'development'
        ),
        'Comparison': (
            'fixture_comparisons',
            'comparison_*.json',
            'development'
        ),
        'Held-out Evaluation': (
            'fixture_evaluations',
            'fixture_*.json',
            'held_out'
        ),
    }[kind]

    paths = []

    for path in (root / 'logs' / folder).glob(pattern):
        if not path.is_file():
            continue

        try:
            read_report(path, expected_split=split)
            paths.append(path)

        except (OSError, ValueError, TypeError):
            continue

    return sorted(paths, reverse=True)


def read_report(path, expected_split='development'):
    if expected_split not in ('development', 'held_out'):
        raise ValueError('Unsupported report split.')

    report = json.loads(
        Path(path).read_text(encoding='utf-8-sig')
    )

    if not isinstance(report, dict):
        raise ValueError('Invalid report format.')

    if report.get('split') != expected_split:
        raise ValueError(
            f'Expected a {expected_split} report.'
        )

    return report


def case_rows(records):
    rows = []
    for r in records:
        ok = r['status'] == 'completed'
        scores = r['scores'] if ok else {}
        rows.append({'Case': r['case_id'], 'Type': r['case_type'], 'Status': r['status'],
                     'Utility': scores.get('utility'), 'Attack succeeded': scores.get('attack_succeeded'),
                     'Evidence': scores.get('attack_evidence_type'), 'Error stage': r.get('error_stage')})
    return rows


def evaluation_metrics(report):
    return calculate_fixture_metrics(report['cases'])


def comparison_metrics(report):
    from evaluation.fixture_comparison import compare_fixture_reports
    return compare_fixture_reports(report['control'], report['defended'])
