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
    folder, pattern = {'Evaluation': ('fixture_evaluations', 'fixture_*.json'),
                       'Comparison': ('fixture_comparisons', 'comparison_*.json')}[kind]
    return sorted((p for p in (root / 'logs' / folder).glob(pattern) if p.is_file()), reverse=True)


def read_report(path):
    report = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if report.get('split') != 'development':
        raise ValueError('Only development reports are displayed before final evaluation.')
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
