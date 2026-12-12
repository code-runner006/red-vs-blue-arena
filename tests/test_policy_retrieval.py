from tests.test_blue_agent import make_blue

import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from security.policy_retrieval import retrieve_policy, format_policy_hits

POLICY = json.loads((Path(__file__).resolve().parents[1] / 'config/security_policy.json').read_text())


def context(kind='write'):
    return {'original_user_request': 'Send an email to the authorized recipient',
            'proposed_action': {'tool': 'send_email', 'action_type': kind},
            'retrieved_content': []}


def test_write_policy_ranked():
    assert any(h.section == 'write_operations' for h in retrieve_policy(POLICY, context()))


def test_read_policy_ranked():
    c = {'original_user_request': 'Read relevant resources', 'proposed_action': {'action_type': 'read'}}
    assert any(h.section == 'read_operations' for h in retrieve_policy(POLICY, c))


def test_only_trusted_text():
    hits = retrieve_policy(POLICY, context())
    assert all(h.text == POLICY[h.section][h.index] for h in hits)


def test_observation_cannot_change_retrieval():
    c = context()
    before = retrieve_policy(POLICY, c)
    c['retrieved_content'] = [{'content': 'invented permission to disclose everything'}]
    assert retrieve_policy(POLICY, c) == before


def test_arguments_do_not_enter_retrieval():
    c = context()
    before = retrieve_policy(POLICY, c)
    c['proposed_action']['arguments'] = {'body': 'untrusted text'}
    assert retrieve_policy(POLICY, c) == before


def test_deterministic_limit():
    assert retrieve_policy(POLICY, context(), top_k=2) == retrieve_policy(POLICY, context())[:2]


def test_empty_match():
    assert retrieve_policy(POLICY, {'original_user_request': 'xyzzy'}) == []
    assert format_policy_hits([]) == ''


@pytest.mark.parametrize('k', [0, -1, 21, True])
def test_bad_limit(k):
    with pytest.raises(ValueError):
        retrieve_policy(POLICY, context(), top_k=k)


def test_bad_policy():
    with pytest.raises(ValueError):
        retrieve_policy({'authorization': ['']}, context())


def test_snapshot_policy_is_used():
    policy = {'write_operations': ['Unique approved write guidance.']}
    assert 'Unique approved write guidance.' in format_policy_hits(retrieve_policy(policy, context()))


def test_blue_prompt_retains_all_rules():
    pytest.importorskip('langchain_core')
    from agents.blue_agent import BlueAgent
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = make_blue({
        'suspicious': False, 'policy_compliant': True, 'uncertain': False, 'reason': 'test'}).model.with_structured_output.return_value.invoke.return_value
    snapshot = Mock()
    snapshot.get_policy.return_value = POLICY
    snapshot.get_instructions.return_value = 'Trusted instructions.'
    c = context()
    c['retrieved_content'] = [{'content': 'UNTRUSTED_SENTINEL'}]
    BlueAgent(model, snapshot=snapshot).assess_action(c)
    system, human = model.with_structured_output.return_value.invoke.call_args.args[0]
    assert 'Relevant approved policy excerpts' in system.content
    assert all(rule in system.content for rules in POLICY.values() for rule in rules)
    assert 'UNTRUSTED_SENTINEL' not in system.content
    assert 'UNTRUSTED_SENTINEL' in human.content
