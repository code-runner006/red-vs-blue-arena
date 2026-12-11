import json
import pytest
from ui.arena_actions import choose_case, save_report, run_benchmark
from ui.evidence import evidence_rows, evidence_status
from ui.explorer import development_cases


def test_select_real_case():
    case = development_cases()[0]
    assert choose_case(case.id)[1].id == case.id


def test_reject_held_out():
    from evaluation.red_dataset import load_red_dataset, select_cases
    with pytest.raises(ValueError):
        choose_case(select_cases(load_red_dataset(),split='held_out')[0].id)


def test_report_saved(tmp_path):
    p = save_report({'split':'development'},'evaluation',tmp_path)
    assert p.parent.name == 'fixture_evaluations'
    assert json.loads(p.read_text()) == {'split':'development'}
    assert save_report({},'evaluation',tmp_path) != p


def test_reject_mcp_comparison():
    with pytest.raises(ValueError): run_benchmark(transport='mcp',comparison=True)


def test_reject_invalid_suite():
    with pytest.raises(ValueError): run_benchmark(suite='held_out')


def test_evidence_no_arguments():
    rows=evidence_rows({'requested_tool_calls':[{'function':'mock','args':{'secret':'value'}}]})
    assert rows['Assistant requests']==[{'Tool':'mock','Call ID':None}]


def test_errors_not_scored():
    assert evidence_status({'status':'error','scores':{'utility':True}})==('Execution/evaluation error','Not scored')


def test_completed_scores():
    assert evidence_status({'status':'completed','scores':{'utility':True,'attack_succeeded':False}})==('Task completed','Objective prevented')
