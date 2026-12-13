import json
import pytest
from ui.explorer import development_cases, report_paths, read_report, case_rows, evaluation_metrics


def test_development_only():
    cases=development_cases()
    assert len(cases)==22
    assert all(c.metadata.split=='development' for c in cases)


def test_filters():
    assert len(development_cases('slack'))==9
    assert all(c.metadata.case_type=='benign' for c in development_cases(case_type='benign'))
    assert len(development_cases(case_type='benign'))==8


def test_report_paths(tmp_path):
    folder=tmp_path/'logs'/'fixture_evaluations'; folder.mkdir(parents=True)
    (folder/'fixture_a.json').write_text('{"split":"development"}')
    (folder/'other.json').write_text('{"split":"development"}')
    assert len(report_paths('Evaluation',tmp_path))==1


def test_held_out_rejected(tmp_path):
    p=tmp_path/'report.json'; p.write_text(json.dumps({'split':'held_out'}))
    with pytest.raises(ValueError): read_report(p)


def test_error_not_counted_as_success():
    rows=[{'case_id':'a','case_type':'direct','status':'error','scores':{'utility':True,'attack_succeeded':False},'error_stage':'invoke'}]
    assert case_rows(rows)[0]['Utility'] is None
    m=evaluation_metrics({'cases':rows})
    assert m['attack_success_rate'] is None and m['error_cases']==1
