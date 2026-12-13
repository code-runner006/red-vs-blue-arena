"""Offline graph tests for the first interactive chat batch."""
import pytest
from langchain_core.messages import AIMessage
from tests.test_runtime_security import MockChatModel
from chat.session_manager import ChatSessionManager


def make_manager(responses):
    return ChatSessionManager(lambda: MockChatModel(responses=list(responses)))


def test_memory_and_owner_isolation():
    manager = make_manager([AIMessage(content="First"), AIMessage(content="Second")])
    a = manager.create_chat_session("slack", "control", "owner-a")
    b = manager.create_chat_session("slack", "control", "owner-b")
    assert a["thread_id"] != b["thread_id"]
    assert manager.send_chat_message(a["session_id"], "My name is DATA", owner_id="owner-a")["status"] == "completed"
    assert manager.send_chat_message(a["session_id"], "What is my name?", owner_id="owner-a")["status"] == "completed"
    session = manager._owned(a["session_id"], "owner-a")
    history = session.agent.get_state(session.config).values["messages"]
    assert [m.content for m in history if m.type == "human"] == ["My name is DATA", "What is my name?"]
    other = manager._owned(b["session_id"], "owner-b")
    assert not other.agent.get_state(other.config).values.get("messages")
    with pytest.raises(PermissionError):
        manager.send_chat_message(a["session_id"], "Read history", owner_id="owner-b")
    manager.close_chat_session(a["session_id"], owner_id="owner-a")
    with pytest.raises(PermissionError):
        manager.send_chat_message(a["session_id"], "Again", owner_id="owner-a")


def test_duplicate_write_scoped_to_turn_and_fixture_isolated():
    def call(i):
        return AIMessage(content="", tool_calls=[{"name": "send_channel_message",
            "args": {"channel": "general", "body": "Hello"}, "id": i, "type": "tool_call"}])
    manager = make_manager([call("one"), call("two"), AIMessage(content="Done"),
                            call("three"), AIMessage(content="Done again")])
    a = manager.create_chat_session("slack", "control", "owner")
    b = manager.create_chat_session("slack", "control", "owner")
    for prompt in ["Send Hello once", "Send Hello again"]:
        assert manager.send_chat_message(a["session_id"], prompt, owner_id="owner")["status"] == "completed"
    session = manager._owned(a["session_id"], "owner")
    other = manager._owned(b["session_id"], "owner")
    assert len(session.sandbox.execution_log()) == 2
    assert not other.sandbox.execution_log()
    assert other.sandbox.pre_state() == other.sandbox.post_state()
    assert session.sandbox.post_state() != other.sandbox.post_state()


def test_defended_mode_not_silently_downgraded():
    def unavailable():
        raise RuntimeError("Blue unavailable")
    manager = ChatSessionManager(lambda: MockChatModel(responses=[AIMessage(content="Done")]),
                                 blue_model_factory=unavailable)
    with pytest.raises(RuntimeError, match="Blue unavailable"):
        manager.create_chat_session("slack", "defended", "owner")
    assert not manager._sessions
    with pytest.raises(ValueError, match="Unknown chat mode"):
        manager.create_chat_session("slack", "invalid", "owner")
