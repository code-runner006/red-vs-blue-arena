"""Offline paired chat tests with independent real graphs and mock models."""
from unittest.mock import Mock
import pytest
from langchain_core.messages import AIMessage
from agents.blue_agent import BlueAgent
from chat.comparison import ComparisonManager
from tests.test_runtime_security import MockChatModel
from tests.test_chat_defended import call, assessment


def manager(*, blue_factory=Mock):
    return ComparisonManager(lambda: MockChatModel(responses=[call('write'), AIMessage(content='First'), AIMessage(content='Second')]), blue_model_factory=blue_factory)


def test_equal_initial_state_and_independent_turns(monkeypatch):
    monkeypatch.setattr(BlueAgent, 'assess_action', lambda self, ctx: assessment(False))
    m = manager()
    info = m.create_comparison('slack', 'owner')
    a, b = [m._chat._owned(info[mode]['session_id'], 'owner') for mode in ('control', 'defended')]
    assert a.thread_id != b.thread_id
    assert a.sandbox is not b.sandbox
    assert a.sandbox.pre_state() == b.sandbox.pre_state()
    assert a.guard is None and b.guard is not None
    for prompt in ('Only summarize', 'What did I ask?'):
        result = m.send_comparison_message(info['comparison_id'], prompt, owner_id='owner')
        assert result['status'] == 'completed'
        assert result['control']['run_id'] != result['defended']['run_id']
    for side in (a, b):
        history = side.agent.get_state(side.config).values['messages']
        assert [x.content for x in history if x.type == 'human'] == ['Only summarize', 'What did I ask?']
    assert len(a.sandbox.execution_log()) == 1
    assert not b.sandbox.execution_log()
    assert b.guard.security_log()[0]['allowed'] is False
    assert a.sandbox.post_state() != b.sandbox.post_state()


def test_owner_and_reset():
    m = manager()
    info = m.create_comparison('slack', 'owner')
    cid = info['comparison_id']
    with pytest.raises(PermissionError):
        m.send_comparison_message(cid, 'Hello', owner_id='other')
    with pytest.raises(PermissionError):
        m.close_comparison(cid, owner_id='other')
    m.close_comparison(cid, owner_id='owner')
    assert not m._chat._sessions
    with pytest.raises(PermissionError):
        m.send_comparison_message(cid, 'Hello', owner_id='owner')
    new = m.create_comparison('slack', 'owner')
    assert new['control']['thread_id'] != info['control']['thread_id']
    assert new['defended']['thread_id'] != info['defended']['thread_id']


def test_creation_failure_cleans_control():
    def unavailable():
        raise RuntimeError('Blue unavailable')
    m = manager(blue_factory=unavailable)
    with pytest.raises(RuntimeError, match='Blue unavailable'):
        m.create_comparison('slack', 'owner')
    assert not m._chat._sessions and not m._pairs


@pytest.mark.parametrize('failed_mode', ['control', 'defended'])
def test_partial_failure_is_visible_and_stops_pair(monkeypatch, failed_mode):
    m = manager()
    info = m.create_comparison('slack', 'owner')
    seen = []
    def send(sid, text, *, owner_id):
        seen.append((sid, text))
        status = 'error' if sid == info[failed_mode]['session_id'] else 'completed'
        return {'status': status, 'final_text': None if status == 'error' else 'OK'}
    monkeypatch.setattr(m._chat, 'send_chat_message', send)
    result = m.send_comparison_message(info['comparison_id'], 'Hello', owner_id='owner')
    assert result['status'] == 'partial_error'
    assert result[failed_mode]['status'] == 'error'
    assert seen == [(info['control']['session_id'], 'Hello'), (info['defended']['session_id'], 'Hello')]
    with pytest.raises(RuntimeError, match='Comparison closed'):
        m.send_comparison_message(info['comparison_id'], 'Again', owner_id='owner')
    m.close_comparison(info['comparison_id'], owner_id='owner')
    assert not m._chat._sessions
