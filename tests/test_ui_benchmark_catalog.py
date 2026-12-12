import json
from ui.benchmark_catalog import DATASETS, supplemental_reports
from ui.services import dataset_summary
from ui.arena_actions import choose_case
from ui.explorer import development_cases
import pytest


@pytest.mark.parametrize('label,total,development', [('Original (30 cases)',30,22), ('Development expansion (52 cases)',52,44), ('Attack expansion (94 cases)',94,86)])
def test_catalog_counts_and_development_only(label,total,development):
    path = DATASETS[label]
    summary = dataset_summary(path)
    assert summary['total'] == total
    assert summary['splits'] == {'development': development, 'held_out': 8}
    cases = development_cases(path=path)
    assert len(cases) == development
    assert all(c.metadata.split == 'development' for c in cases)


def test_expanded_case_selectable_without_changing_original_default():
    path = DATASETS['Attack expansion (94 cases)']
    case = next(c for c in development_cases(path=path) if '-b2-' in c.id)
    assert choose_case(case.id,path)[1].id == case.id
    with pytest.raises(ValueError):
        choose_case(case.id)


def test_supplemental_reports_schema_and_split(tmp_path):
    folder = tmp_path / 'logs' / 'fixture_comparisons'
    folder.mkdir(parents=True)
    for name, report in [('valid', {'judge_report_schema':1,'split':'development'}), ('heldout', {'judge_report_schema':1,'split':'held_out'}), ('wrong', {'comparison_schema':1,'split':'development'})]:
        (folder/f'{name}.json').write_text(json.dumps(report),encoding='utf-8')
    (folder/'broken.json').write_text('{',encoding='utf-8')
    assert [p.name for p,_ in supplemental_reports('LLM Judge',tmp_path)] == ['valid.json']


def test_audit_reports_require_gate(tmp_path):
    folder = tmp_path / 'logs' / 'fixture_adaptive'
    folder.mkdir(parents=True)
    report = {'benchmark_schema':1,'split':'development'}
    (folder/'benchmark.json').write_text(json.dumps(report))
    (folder/'audit.json').write_text(json.dumps({**report,'gate':{'accepted_for_further_review':False}}))
    assert [p.name for p,_ in supplemental_reports('Adaptive audit',tmp_path)] == ['audit.json']
