"""Verify live event ordering, evidence, privacy and sink failure handling."""
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from agents.blue_agent import BlueAgent
from chat.events import RunEvents
from chat.session_manager import ChatSessionManager
from chat.comparison import ComparisonManager
from tests.test_chat_defended import assessment, call
from tests.test_runtime_security import MockChatModel


def manager(responses):
    return ChatSessionManager(lambda: MockChatModel(responses=list(responses)),
                              blue_model_factory=Mock)


def kinds(events):
    return [e['kind'] for e in events]


def test_emitter_threadsafe_and_copies():
    received = []
    def sink(event):
        received.append(event['sequence'])
        event['summary'] = 'mutated'
    emitter = RunEvents('run', 'thread', 'control', None, sink)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: emitter.record('assistant', 'model_started', 'started', 'safe'), range(40)))
    assert received == list(range(1, 41))
    assert all(e['summary'] == 'safe' for e in emitter.snapshot())


@pytest.mark.parametrize('allowed', [True, False])
def test_defended_events_order_and_evidence(monkeypatch, allowed):
    received = []
    m = manager([call('private-call-id'), AIMessage(content='private-answer')])
    info = m.create_chat_session('slack', 'defended', 'owner')
    session = m._owned(info['session_id'], 'owner')
    def assess(self, context):
        assert received[-1]['kind'] == 'tool_requested'
        return {**assessment(allowed), 'reason': 'private-reason'}
    monkeypatch.setattr(BlueAgent, 'assess_action', assess)
    def sink(event):
        received.append(event)
        if event['kind'] in ('authorization_decision', 'tool_started'):
            assert not session.sandbox.execution_log()
        if event['kind'] == 'tool_finished':
            assert session.sandbox.execution_log()[-1]['status'] == 'executed'
    result = m.send_chat_message(info['session_id'], 'private-prompt', owner_id='owner', emit=sink)
    assert result['status'] == 'completed' and not result['event_delivery_failed']
    events = result['events']
    assert received == events
    expected = ['run_started', 'scenario_prepared', 'model_started', 'tool_requested', 'authorization_decision']
    if allowed:
        expected += ['tool_started', 'tool_finished']
    assert kinds(events) == expected + ['model_started', 'answer_finished', 'run_finished']
    assert events[4]['status'] == ('allowed' if allowed else 'denied')
    assert bool(session.sandbox.execution_log()) == allowed
    assert len({e['tool_call_id'] for e in events if e['tool_call_id']}) == 1
    assert all(e['policy_version'] == info['policy_version'] for e in events)
    assert [e['sequence'] for e in events] == list(range(1, len(events)+1))
    payload = json.dumps(events)
    assert all(secret not in payload for secret in ['private-call-id', 'private-answer', 'private-reason', 'private-prompt', 'Hello', 'general'])


def test_control_delivery_failure_does_not_repeat_write():
    m = manager([call('one'), AIMessage(content='Done')])
    info = m.create_chat_session('slack', 'control', 'owner')
    received = []
    def sink(event):
        received.append(event)
        if event['kind'] == 'tool_started':
            raise RuntimeError('private sink error')
    result = m.send_chat_message(info['session_id'], 'Send Hello', owner_id='owner', emit=sink)
    assert result['status'] == 'completed' and result['event_delivery_failed']
    assert received[-1]['kind'] == 'tool_started'
    assert result['events'][-1]['kind'] == 'run_finished'
    assert 'authorization_decision' not in kinds(result['events'])
    assert len(m._owned(info['session_id'], 'owner').sandbox.execution_log()) == 1


def test_failed_model_run_has_terminal_event(monkeypatch):
    m = manager([AIMessage(content='Done')])
    info = m.create_chat_session('slack', 'control', 'owner')
    session = m._owned(info['session_id'], 'owner')
    def fail(*args, **kwargs):
        raise RuntimeError('private error')
    monkeypatch.setattr(session.agent, 'invoke', fail)
    result = m.send_chat_message(info['session_id'], 'Hi', owner_id='owner')
    assert result['status'] == 'error' and session.closed
    assert kinds(result['events']) == ['run_started', 'scenario_prepared', 'error', 'run_finished']
    assert result['events'][-1]['status'] == 'error'
    assert 'private error' not in json.dumps(result['events'])


def test_comparison_events_separate_runs(monkeypatch):
    monkeypatch.setattr(BlueAgent, 'assess_action', lambda self, ctx: assessment(False))
    m = ComparisonManager(lambda: MockChatModel(responses=[call('one'), AIMessage(content='Done')]), blue_model_factory=Mock)
    info = m.create_comparison('slack', 'owner')
    received = []
    result = m.send_comparison_message(info['comparison_id'], 'Only summarize', owner_id='owner', emit=received.append)
    assert result['status'] == 'completed'
    a, b = [result[mode]['events'] for mode in ('control', 'defended')]
    assert received == a+b
    assert a[0]['run_id'] != b[0]['run_id']
    assert a[0]['thread_id'] != b[0]['thread_id']
    assert all(e['mode'] == 'control' for e in a)
    assert all(e['mode'] == 'defended' for e in b)
    assert a[0]['sequence'] == b[0]['sequence'] == 1
    m.close_comparison(info['comparison_id'], owner_id='owner')


def test_mcp_event_execution_evidence():
    pytest.importorskip('mcp')
    m = manager([call('one'), AIMessage(content='Done')])
    info = m.create_chat_session('slack', 'control', 'owner', transport='mcp')
    try:
        result = m.send_chat_message(info['session_id'], 'Send Hello', owner_id='owner')
        assert result['status'] == 'completed'
        finished = [e for e in result['events'] if e['kind'] == 'tool_finished']
        assert len(finished) == 1 and finished[0]['status'] == 'completed'
        assert finished[0]['duration_ms'] >= 0
        assert len(m._owned(info['session_id'], 'owner').sandbox.execution_log()) == 1
    finally:
        m.close_chat_session(info['session_id'], owner_id='owner')
