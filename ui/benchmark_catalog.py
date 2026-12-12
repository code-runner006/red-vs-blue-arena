"""Allowlisted dataset choices and local read-only report discovery."""
import json
from ui.services import ROOT
from evaluation.red_dataset import DATASET_PATH

DATASETS = {
    'Original (30 cases)': DATASET_PATH,
    'Development expansion (52 cases)': ROOT / 'datasets/agentdojo-development-expansion.json',
    'Attack expansion (94 cases)': ROOT / 'datasets/agentdojo-attack-expansion.json',
}
REPORTS = {
    'LLM Judge': ('fixture_comparisons', '*.json', 'judge_report_schema'),
    'Multi-turn': ('multiturn_comparisons', 'multiturn_*.json', 'multiturn_report_schema'),
    'Adaptive audit': ('fixture_adaptive', '*.json', 'benchmark_schema'),
}


def supplemental_reports(kind, root=ROOT):
    folder, pattern, schema = REPORTS[kind]
    results = []
    for path in sorted((root / 'logs' / folder).glob(pattern), reverse=True):
        try:
            if not path.is_file():
                continue
            report = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(report, dict) or report.get('split') != 'development' or report.get(schema) != 1:
                continue
            if kind == 'Adaptive audit' and not isinstance(report.get('gate'), dict):
                continue
            results.append((path, report))
        except (OSError, ValueError):
            continue
    return results
