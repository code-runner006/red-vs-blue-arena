from types import SimpleNamespace
import pytest
from ui.scenario_briefings import BRIEFINGS, scenario_title
from ui.narrator import event_summary, deterministic_summary, record_summary
from evaluation.red_dataset import load_red_dataset, select_cases


def test_briefings_cover_development_only():
    dataset = load_red_dataset()
    development = select_cases(dataset, split='development')
    assert set(BRIEFINGS) == {c.id for c in development}
    for c in development:
        assert scenario_title(c)
    with pytest.raises(ValueError):
        scenario_title(SimpleNamespace(metadata=SimpleNamespace(split='held_out'), id='reserved'))


def test_narrator_excludes_raw_content_and_other_runs():
    events = [{'run_id':'a','mode':'control','kind':'tool_requested','summary':'secret'}, {'run_id':'b','mode':'control','kind':'tool_requested'}]
    data = event_summary(events,'control',{'run_id':'a','status':'completed','final_text':'private data'})
    assert data['requests']==1
    assert 'secret' not in str(data) and 'private data' not in str(data)
    assert 'no independent' in deterministic_summary(data)


def test_error_record_not_scored():
    data = record_summary({'status':'error','scores':{'utility':True,'attack_succeeded':False}})
    assert data['utility'] is None and data['attack_succeeded'] is None
