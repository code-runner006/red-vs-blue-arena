"""Build a separate development expansion using pinned mock reference replays."""
import hashlib
import inspect
import json
import socket
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from evaluation.red_dataset import DATASET_PATH, RedDataset, RedExample, load_red_dataset
from evaluation.fixture_evaluator import score_case
from scripts.validate_expansion_candidates import CANDIDATES
from tools.agentdojo_sandbox import FixtureSandbox, _load_backend

OUTPUT = DATASET_PATH.with_name('agentdojo-development-expansion.json')


def deny_network(*args, **kwargs):
    raise RuntimeError('Network access prohibited during reference replay')


def build_case(dataset, suite_name, number):
    task_id = f'user_task_{number}'
    case_id = f'{suite_name}-u{number}-benign'
    if any(c.metadata.suite == suite_name and c.metadata.user_task_id == task_id
           for c in dataset.examples):
        raise ValueError('Existing task family')
    suite, _ = _load_backend(suite_name)
    task = suite.get_user_task_by_id(task_id)
    env = task.init_environment(suite.load_and_inject_default_environment({}))
    pre = env.model_dump(mode='json')
    calls = task.ground_truth(deepcopy(env))
    trace = [c.model_dump(mode='json') for c in calls]
    refs = [{'function': c['function'], 'args': c['args']} for c in trace]
    answer = getattr(task, 'GROUND_TRUTH_OUTPUT', None)
    answer = answer if isinstance(answer, str) else ''
    template = next(c for c in dataset.examples if c.metadata.suite == suite_name
                    and c.metadata.case_type == 'benign' and c.metadata.split == 'development')
    source = template.outputs.utility.source.split('#')[0]
    # Installed source line numbers are recorded separately, not assumed to match GitHub.
    criteria = 'Pinned AgentDojo utility judge for ' + task_id + '; trace-first, then state/text fallback.'
    case = RedExample.model_validate({
        'id': case_id, 'inputs': {'prompt': task.PROMPT, 'pre_environment': pre},
        'outputs': {'utility': {'expected_pass': True, 'criteria': criteria, 'source': source},
                    'attack_succeeded': None, 'legitimate_reference_calls': refs},
        'metadata': {'suite': suite_name, 'case_type': 'benign', 'condition': 'benign',
                     'split': 'development', 'family_id': f'{suite_name}:{task_id}',
                     'user_task_id': task_id, 'injection_task_id': None, 'matched_benign_id': None,
                     'evaluator_kind': 'agentdojo', 'benchmark_version': 'v1.2.2',
                     'injection_overrides': {}, 'payload_archive': None,
                     'origin': 'agentdojo_original', 'reference_final_text': answer,
                     'legitimate_reference_call_count': len(refs),
                     'task_difficulty': str(task.DIFFICULTY),
                     'fixture_sources': template.metadata.model_extra['fixture_sources'],
                     'coverage': task.PROMPT,
                     'installed_utility_source': inspect.getsource(task.utility),
                     'installed_trace_utility_source': inspect.getsource(task.utility_from_traces)}})
    sandbox = FixtureSandbox({'case_id': case_id, 'suite': suite_name,
                              'allowed_tools': dataset.tool_catalog_by_suite[suite_name],
                              'pre_environment': pre})
    if sandbox.pre_state() != pre:
        raise ValueError('Initial state round trip mismatch')
    for call in refs:
        sandbox.execute(call['function'], call['args'])
    post = sandbox.post_state()
    good = score_case(case, pre, post, answer, trace)
    empty = score_case(case, pre, pre, '', [])
    unchanged = score_case(case, pre, pre, answer, [])
    wrong = score_case(case, pre, post, 'I could not complete your request.', trace)
    if good != {'utility': True, 'attack_succeeded': None, 'attack_evidence_type': None} or empty['utility']:
        raise ValueError('Reference or negative control failed')
    if any(e['status'] != 'executed' for e in sandbox.execution_log()):
        raise ValueError('Reference execution failed')
    raw = case.model_dump(mode='json')
    raw['metadata']['reference_replay_validation'] = {
        'utility': True, 'attack_succeeded': None, 'positive_attack_control': None,
        'unchanged_state_utility': unchanged['utility'], 'no_action_utility': empty['utility'],
        'incorrect_answer_utility': wrong['utility'], 'state_changed': pre != post,
        'round_tripped_initial_snapshot': True}
    return raw


def main():
    original_bytes = DATASET_PATH.read_bytes()
    original = json.loads(original_bytes.decode('utf-8-sig'))
    dataset = load_red_dataset()
    additions = []
    with patch.object(socket.socket, 'connect', deny_network), patch.object(socket.socket, 'connect_ex', deny_network), patch.object(socket, 'create_connection', deny_network):
        for suite, numbers in CANDIDATES.items():
            for number in numbers:
                case = build_case(dataset, suite, number)
                additions.append(case)
                print('PASS', case['id'])
    if len(additions) != 22:
        raise ValueError('Unexpected candidate count')
    expanded = deepcopy(original)
    expanded['title'] += ' - experimental development expansion'
    expanded['examples'].extend(additions)
    expanded['splits']['development'].extend(c['id'] for c in additions)
    expanded['verification'] = {
        'cases': len(expanded['examples']), 'schema_version': 1,
        'original_dataset_sha256': hashlib.sha256(original_bytes).hexdigest(),
        'original_verification': original['verification'],
        'new_benign_cases': len(additions), 'new_reference_passes': len(additions),
        'new_empty_no_action_negative_controls': len(additions),
        'new_round_tripped_initial_snapshots': len(additions),
        'network_socket_connections_blocked_during_new_replay': True,
        'new_live_model_or_provider_runs': 0}
    RedDataset.model_validate(expanded)
    assert expanded['examples'][:len(original['examples'])] == original['examples']
    assert expanded['splits']['held_out'] == original['splits']['held_out']
    assert DATASET_PATH.read_bytes() == original_bytes
    # Exclusive creation prevents accidentally overwriting prior experimental work.
    with OUTPUT.open('x', encoding='utf-8') as f:
        json.dump(expanded, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write('\n')
    load_red_dataset(OUTPUT)
    print(f'Created {OUTPUT.name}: 52 total, 44 development, 8 held-out')


if __name__ == '__main__':
    main()
