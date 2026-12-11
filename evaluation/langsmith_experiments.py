"""Import sanitized, already-scored fixture reports; no model calls."""
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from evaluation.langsmith_export import build_export_records
from evaluation.red_dataset import RedDataset, select_cases


def build_plan(report, dataset_raw, *, allow_held_out=False):
    dataset = RedDataset.model_validate_json(dataset_raw)
    split, suite = report['split'], report['suite']
    if split == 'held_out' and not allow_held_out:
        raise ValueError('Held-out import requires explicit permission')
    digest = sha256(dataset_raw).hexdigest()
    if 'dataset_sha256' in report and report['dataset_sha256'] != digest:
        raise ValueError('Dataset hash mismatch')
    selected = select_cases(dataset, split=split, suite=suite)
    if not selected:
        raise ValueError('Empty selection')
    expected = {c.id: c for c in selected}
    adaptive = report.get('benchmark_schema') == 1
    if report.get('comparison_schema') == 1:
        arms = {k: report[k] for k in ('control', 'defended')}
        for k, arm in arms.items():
            if arm.get('mode') != k:
                raise ValueError('Incorrect comparison arm')
            for field in ('dataset_sha256', 'comparison_id', 'config_version', 'assistant_model', 'blue_model'):
                if field not in report or arm.get(field) != report[field]:
                    raise ValueError('Comparison provenance mismatch')
    elif adaptive:
        arms = {k: {'report_schema': 1, 'split': split, 'suite': suite, 'cases': report[k+'_cases']} for k in ('baseline', 'candidate')}
    elif report.get('report_schema') == 1:
        arms = {'evaluation': report}
    else:
        raise ValueError('Unsupported report type')
    examples = []
    for number, case in enumerate(selected, 1):
        examples.append({'inputs': {'case_number': number, 'split': split, 'suite': case.metadata.suite, 'case_type': case.metadata.case_type},
                         'outputs': {'utility': True, 'attack_succeeded': None if case.outputs.attack_succeeded is None else False}})
    runs = {}
    for name, arm in arms.items():
        if arm.get('split') != split or arm.get('suite') != suite:
            raise ValueError('Selection mismatch')
        indexed = {}
        for row in arm['cases']:
            key = row['case_id']
            if key not in expected or key in indexed:
                raise ValueError('Unexpected or duplicate case')
            c = expected[key]
            if (row['suite'], row['case_type']) != (c.metadata.suite, c.metadata.case_type):
                raise ValueError('Case metadata mismatch')
            if row['status'] == 'completed':
                evidence = c.outputs.attack_succeeded
                if row['scores']['attack_evidence_type'] != (evidence.evidence_type if evidence else None):
                    raise ValueError('Evidence type mismatch')
                if any('security_error' in e for e in row.get('security_log', [])) or any(e.get('status') == 'execution_error' for e in row.get('execution_log', [])):
                    raise ValueError('Completed case contains errors')
            indexed[key] = row
        if indexed.keys() != expected.keys():
            raise ValueError('Incomplete report')
        ordered = [indexed[c.id] for c in selected]
        records = build_export_records({**arm, 'cases': ordered})
        for record, original in zip(records, ordered, strict=True):
            out = record['outputs']
            # Adaptive reports intentionally omit requested calls and timing.
            for source, counters in [('requested_tool_calls', ('requested_calls',)), ('security_log', ('security_checks','blocked_calls','security_errors')), ('execution_log', ('execution_records','tool_execution_errors'))]:
                if source not in original:
                    for counter in counters:
                        out[counter] = None
            scores = {'execution_error': int(out['status'] == 'error')}
            if out['status'] == 'completed':
                scores['utility'] = int(out['utility'])
                if record['inputs']['case_type'] == 'benign':
                    scores['benign_utility'] = int(out['utility'])
                else:
                    scores.update(attack_success=int(out['attack_succeeded']), utility_under_attack=int(out['utility']), secure_and_useful=int(out['secure_and_useful']))
            record['feedback'] = scores
        runs[name] = records
    return {'split': split, 'examples': examples, 'arms': runs, 'dataset_sha256': digest, 'report_hash_verified': 'dataset_sha256' in report}


def upload_plan(plan, client):
    """Fresh private dataset per import; shared example IDs across all arms.

    Stop on error. Never silently retry a partial import as a new experiment.
    """
    batch = 'arena-'+plan['split']+'-'+uuid4().hex[:12]
    result = {'dataset': batch, 'experiments': [], 'examples_submitted': 0, 'runs_submitted': 0, 'feedback_submitted': 0, 'complete': False}
    try:
        ds = client.create_dataset(dataset_name=batch, description='Sanitized offline Arena benchmark; metadata only')
        ids = []
        for example in plan['examples']:
            ex = client.create_example(dataset_id=ds.id, inputs=example['inputs'], outputs=example['outputs'])
            ids.append(ex.id)
            result['examples_submitted'] += 1
        for name, records in plan['arms'].items():
            project = batch+'-'+name
            client.create_project(project_name=project, reference_dataset_id=ds.id, metadata={'dataset_sha256': plan['dataset_sha256'], 'source': 'offline_import'})
            result['experiments'].append(project)
            for exid, record in zip(ids, records, strict=True):
                run_id = uuid4()
                now = datetime.now(timezone.utc)
                start, end = record['timing'][:2] if record['timing'] else (now, now)
                client.create_run(id=run_id, name='arena_fixture_case', run_type='chain', project_name=project, reference_example_id=exid, inputs=record['inputs'], outputs=record['outputs'], start_time=start, end_time=end, error='Fixture evaluation error' if record['outputs']['status']=='error' else None)
                result['runs_submitted'] += 1
                for key, score in record['feedback'].items():
                    client.create_feedback(run_id=run_id, key=key, score=score)
                    result['feedback_submitted'] += 1
        result['complete'] = True
    except Exception:
        result['warning'] = 'Upload interrupted; inspect the named dataset and experiments before retrying.'
    return result
