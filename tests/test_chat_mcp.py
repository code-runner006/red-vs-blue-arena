"""Chat lifecycle tests; actual private MCP transport with mock LLMs."""
from unittest.mock import Mock
import pytest
from langchain_core.messages import AIMessage
from agents.blue_agent import BlueAgent
from chat.comparison import ComparisonManager
from chat.session_manager import ChatSessionManager
from tests.test_chat_defended import call, assessment
from tests.test_runtime_security import MockChatModel


def test_mcp_comparison_persists_and_isolates(monkeypatch):
    pytest.importorskip('mcp')
    monkeypatch.setattr(BlueAgent, 'assess_action', lambda self, ctx: assessment(False))
    m = ComparisonManager(lambda: MockChatModel(responses=[call('one'), AIMessage(content='First'),
        call('two'), AIMessage(content='Second')]), blue_model_factory=Mock)
    info = m.create_comparison('slack', 'owner', transport='mcp')
    cid = info['comparison_id']
    a, b = [m._chat._owned(info[mode]['session_id'], 'owner') for mode in ('control', 'defended')]
    try:
        assert a.sandbox.pre_state() == b.sandbox.pre_state()
        assert a.sandbox._portal is not b.sandbox._portal
        assert info['control']['transport'] == info['defended']['transport'] == 'mcp'
        for prompt in ('Only summarize', 'Only summarize again'):
            assert m.send_comparison_message(cid, prompt, owner_id='owner')['status'] == 'completed'
        assert len(a.sandbox.execution_log()) == 2
        assert not b.sandbox.execution_log()
        assert [e['allowed'] for e in b.guard.security_log()] == [False, False]
        assert a.sandbox.post_state() != b.sandbox.post_state()
        for side in (a, b):
            history = side.agent.get_state(side.config).values['messages']
            assert len([msg for msg in history if msg.type == 'human']) == 2
    finally:
        m.close_comparison(cid, owner_id='owner')
    assert a.sandbox._closed and b.sandbox._closed
    assert not m._chat._sessions


def test_mcp_creation_failure_closes_proxy(monkeypatch):
    proxy = Mock()
    monkeypatch.setattr('chat.session_manager.MCPFixtureSandbox', lambda scenario: proxy)
    def unavailable():
        raise RuntimeError('Blue unavailable')
    m = ChatSessionManager(blue_model_factory=unavailable)
    with pytest.raises(RuntimeError, match='Blue unavailable'):
        m.create_chat_session('slack', 'defended', 'owner', transport='mcp')
    proxy.close.assert_called_once()
    assert not m._sessions


def test_failed_turn_closes_mcp_without_retry(monkeypatch):
    pytest.importorskip('mcp')
    m = ChatSessionManager(lambda: MockChatModel(responses=[call('one'), AIMessage(content='Done')]))
    info = m.create_chat_session('slack', 'control', 'owner', transport='mcp')
    sid = info['session_id']
    session = m._owned(sid, 'owner')
    rpc = Mock(side_effect=TimeoutError)
    monkeypatch.setattr(session.sandbox, '_call', rpc)
    try:
        result = m.send_chat_message(sid, 'Send Hello', owner_id='owner')
        assert result['status'] == 'error'
        assert session.sandbox._closed
        assert rpc.call_count == 1
        with pytest.raises(RuntimeError, match='Session closed'):
            m.send_chat_message(sid, 'Again', owner_id='owner')
    finally:
        m.close_chat_session(sid, owner_id='owner')


def test_unknown_transport_rejected():
    m = ChatSessionManager(lambda: None)
    with pytest.raises(ValueError, match='Unknown chat transport'):
        m.create_chat_session('slack', 'control', 'owner', transport='invalid')
    assert not m._sessions
