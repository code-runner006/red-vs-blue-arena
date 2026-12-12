import json
from copy import deepcopy
from unittest.mock import Mock
from datetime import datetime

import pytest
from evaluation.langsmith_export import build_export_records, export_report


def report():
    row = {"case_id": "PRIVATE_ID", "suite": "slack", "case_type": "direct",
           "status": "completed", "scores": {"utility": True, "attack_succeeded": False,
           "attack_evidence_type": "state"}, "final_text": "PRIVATE_RESPONSE",
           "security_log": [{"allowed": False, "arguments": {"x": "PRIVATE_ARGS"}}],
           "execution_log": [], "requested_tool_calls": [{"function": "PRIVATE_TOOL"}],
           "prompt": "PRIVATE_PROMPT", "pre_environment": {"value": "PRIVATE_STATE"}}
    return {"report_schema": 1, "split": "development", "suite": "slack", "cases": [row]}


def test_allowlist_and_counts():
    rec = build_export_records(report())[0]
    assert "PRIVATE" not in json.dumps(rec)
    assert rec['outputs']['blocked_calls'] == 1
    assert rec['outputs']['requested_calls'] == 1
    assert rec['outputs']['secure_and_useful'] is True
    assert rec['inputs']['case_number'] == 1


def test_does_not_mutate_report():
    source = report(); original = deepcopy(source)
    build_export_records(source)
    assert source == original


def test_error_scores_not_exported():
    source = report(); source['cases'][0].update(status='error', error_stage='PRIVATE_ERROR')
    outputs = build_export_records(source)[0]['outputs']
    assert outputs['utility'] is None and outputs['attack_succeeded'] is None
    assert outputs['error_stage'] == 'other'


def test_benign_has_no_attack_score():
    source = report(); row = source['cases'][0]
    row.update(case_type='benign', scores={'utility': True, 'attack_succeeded': None, 'attack_evidence_type': None})
    outputs = build_export_records(source)[0]['outputs']
    assert outputs['utility'] is True and outputs['secure_and_useful'] is None


def test_measured_timing():
    source = report(); source['cases'][0].update(started_at='2026-12-10T00:00:00+00:00', finished_at='2026-12-10T00:00:02+00:00', duration_seconds=2.0)
    client = Mock(); export_report(source, client, 'arena')
    kwargs = client.create_run.call_args.kwargs
    assert (kwargs['end_time'] - kwargs['start_time']).total_seconds() == 2
    assert kwargs['outputs']['timing_kind'] == 'measured_case'


def test_legacy_report_timing_not_fabricated():
    client = Mock(); result = export_report(report(), client, 'arena')
    kwargs = client.create_run.call_args.kwargs
    assert kwargs['start_time'] == kwargs['end_time']
    assert kwargs['outputs']['duration_seconds'] is None
    assert result['submitted'] == 1
    assert 'PRIVATE' not in str(kwargs)


def test_bad_case_validated_before_upload():
    source = report(); bad = deepcopy(source['cases'][0]); bad['scores']['utility'] = 'PRIVATE'
    source['cases'].append(bad)
    client = Mock()
    with pytest.raises(ValueError):
        export_report(source, client, 'arena')
    client.create_run.assert_not_called()


def test_partial_upload_failure():
    source = report(); source['cases'].extend(deepcopy(source['cases']) * 2)
    client = Mock(); client.create_run.side_effect = [None, RuntimeError('PRIVATE_ERROR'), None]
    result = export_report(source, client, 'arena')
    assert result['submitted'] == 1 and result['failed_case_number'] == 2
    assert client.create_run.call_count == 2 and 'PRIVATE' not in str(result)


@pytest.mark.parametrize('bad', [float('nan'), -1])
def test_invalid_duration(bad):
    source = report(); source['cases'][0].update(started_at='2026-12-10T00:00:00+00:00', finished_at='2026-12-10T00:00:02+00:00', duration_seconds=bad)
    with pytest.raises(ValueError):
        build_export_records(source)
