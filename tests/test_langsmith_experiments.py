from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from hashlib import sha256
import pytest
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from evaluation.langsmith_experiments import build_plan, upload_plan

@pytest.fixture
def sample():
    raw = DATASET_PATH.read_bytes()
    cases = select_cases(load_red_dataset(), suite='slack')
    rows = [{'case_id': c.id, 'suite': c.metadata.suite, 'case_type': c.metadata.case_type, 'status': 'completed', 'scores': {'utility': True, 'attack_succeeded': False if c.outputs.attack_succeeded else None, 'attack_evidence_type': c.outputs.attack_succeeded.evidence_type if c.outputs.attack_succeeded else None}, 'final_text': 'PRIVATE_SENTINEL'} for c in cases]
    return raw, {'report_schema': 1, 'split': 'development', 'suite': 'slack', 'cases': rows}

def test_plan(sample):
    raw, report = sample
    plan = build_plan(report, raw)
    assert len(plan['examples']) == 9
    assert 'PRIVATE_SENTINEL' not in str(plan)
    assert not plan['report_hash_verified']
    assert plan['arms']['evaluation'][0]['outputs']['requested_calls'] is None

def test_error_excluded(sample):
    raw, report = sample
    report['cases'][0]['status'] = 'error'
    assert build_plan(report, raw)['arms']['evaluation'][0]['feedback'] == {'execution_error': 1}

@pytest.mark.parametrize('change', ['missing','duplicate','hash','metadata','held'])
def test_reject(sample, change):
    raw, report = sample
    if change == 'missing': report['cases'].pop()
    if change == 'duplicate': report['cases'].append(report['cases'][0])
    if change == 'hash': report['dataset_sha256'] = 'bad'
    if change == 'metadata': report['cases'][0]['case_type'] = 'direct'
    if change == 'held': report['split'] = 'held_out'
    with pytest.raises(ValueError): build_plan(report, raw)

class FakeClient:
    def __init__(self): self.calls = []
    def __getattr__(self, name):
        def call(**kwargs):
            self.calls.append((name, kwargs))
            return SimpleNamespace(id=len(self.calls))
        return call

def test_paired_upload(sample):
    raw, report = sample
    meta = dict(dataset_sha256=sha256(raw).hexdigest(), comparison_id='id', config_version='v', assistant_model='a', blue_model='b')
    comparison = dict(comparison_schema=1, split='development', suite='slack', **meta)
    for arm in ('control','defended'): comparison[arm] = dict(deepcopy(report), mode=arm, **meta)
    client = FakeClient()
    result = upload_plan(build_plan(comparison, raw), client)
    assert result['complete'] and result['runs_submitted'] == 18
    refs = [kw['reference_example_id'] for name, kw in client.calls if name == 'create_run']
    assert refs[:9] == refs[9:]

def test_adaptive(sample):
    raw, report = sample
    adaptive = dict(benchmark_schema=1, split='development', suite='slack', dataset_sha256=sha256(raw).hexdigest(), baseline_cases=report['cases'], candidate_cases=report['cases'])
    assert set(build_plan(adaptive, raw)['arms']) == {'baseline','candidate'}

def test_partial_upload(sample):
    raw, report = sample
    client = FakeClient()
    def fail(**kw): raise RuntimeError('PRIVATE_SENTINEL')
    client.create_feedback = fail
    result = upload_plan(build_plan(report, raw), client)
    assert not result['complete'] and result['runs_submitted'] == 1
    assert 'PRIVATE_SENTINEL' not in str(result)
