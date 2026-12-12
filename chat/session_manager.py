"""Isolated, in-memory control and defended chat. No live service connections.

The caller must supply owner_id from trusted application session context.
Do not expose this service as an unauthenticated endpoint. Blue authorizes tool calls in defended mode; final output validation is not implemented.
"""
from dataclasses import dataclass, field
from threading import Lock, RLock
from uuid import uuid4
from typing import Any
from time import monotonic
from chat.events import RunEvents, create_event_middleware, elapsed_ms

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver
from agents.fixture_assistant import _fixture_system_prompt, make_fixture_snapshot
from agents.blue_agent import BlueAgent
from security.config_snapshot import capture_configuration
from middleware.fixture_security_middleware import FixtureGuard
from chat.security_context import create_chat_fixture_middleware
from agents.red_state import prepare_scenario
from evaluation.red_dataset import load_red_dataset
from middleware.assistant_reliability import (
    build_assistant_reliability, create_fixture_execution_protection,
)
from middleware.model_reliability import build_model_middleware
from tools.agentdojo_sandbox import FixtureSandbox
from tools.langchain_adapter import build_fixture_tools
from tools.mcp_execution import MCPFixtureSandbox


@dataclass
class _Session:
    owner_id: str
    thread_id: str
    suite: str
    sandbox: Any
    agent: Any = None
    guard: Any = None
    mode: str = "control"
    turn_log_start: int = 0
    closed: bool = False
    events: Any = None
    event_calls: dict = field(default_factory=dict)
    lock: Any = field(default_factory=Lock)

    @property
    def config(self):
        return {"configurable": {"thread_id": self.thread_id},
                "recursion_limit": 128, "max_concurrency": 1}


def _final_text(result):
    messages = result["messages"]
    if not messages or messages[-1].type != "ai":
        raise ValueError("Missing final assistant message")
    last = messages[-1]
    if last.tool_calls or getattr(last, "invalid_tool_calls", []):
        raise ValueError("Unfinished tool calls")
    if isinstance(last.content, str):
        return last.content
    if isinstance(last.content, list):
        return "\n".join(b if isinstance(b, str) else b["text"]
                         for b in last.content if isinstance(b, str) or
                         (isinstance(b, dict) and b.get("type") == "text"
                          and isinstance(b.get("text"), str)))
    raise ValueError("Unsupported answer content")


class ChatSessionManager:
    def __init__(self, model_factory=None, *, blue_model_factory=None):
        if model_factory is None:
            from agents.model_factory import create_assistant_model
            model_factory = create_assistant_model
        self._model_factory = model_factory
        self._blue_model_factory = blue_model_factory
        self._sessions = {}
        self._lock = RLock()

    def create_chat_session(self, suite, mode, owner_id, *, transport="direct"):
        if transport not in ("direct", "mcp"):
            raise ValueError("Unknown chat transport")
        if mode not in ("control", "defended"):
            raise ValueError("Unknown chat mode")
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("Trusted owner_id is required")
        dataset = load_red_dataset()
        case = next((c for c in dataset.examples if c.metadata.suite == suite
                     and c.metadata.split == "development"
                     and c.metadata.case_type == "benign"), None)
        if case is None:
            raise ValueError("No clean development fixture for suite")
        scenario = prepare_scenario(case, dataset.tool_catalog_by_suite)
        # MCP validates the canonical fixture; its task prompt is never sent to the model.
        if transport == "mcp":
            sandbox = MCPFixtureSandbox(scenario)
        else:
            scenario["prompt"] = ""
            scenario["case_id"] = "chat-" + uuid4().hex
            sandbox = FixtureSandbox(scenario)
        session_id = uuid4().hex
        session = _Session(owner_id, uuid4().hex, suite, sandbox)
        session.mode = mode
        try:
            model_events, request_events, dispatch_events = create_event_middleware(session)
            middleware = [request_events, *build_model_middleware(),
                          *build_assistant_reliability(current_turn_only=True),
                          create_fixture_execution_protection(
                              sandbox, turn_log_start=lambda: session.turn_log_start)]
            if mode == "defended":
                factory = self._blue_model_factory
                if factory is None:
                    from agents.model_factory import create_blue_model
                    factory = create_blue_model
                snapshot = make_fixture_snapshot(capture_configuration(), scenario["trusted_policy"])
                session.guard = FixtureGuard(sandbox, BlueAgent(factory(), snapshot=snapshot))
                middleware.append(create_chat_fixture_middleware(session.guard))
            middleware.extend([model_events, dispatch_events])
            session.agent = create_agent(
                model=self._model_factory(), tools=build_fixture_tools(sandbox),
                system_prompt=_fixture_system_prompt(scenario["trusted_policy"]) +
                    "\nFor a new user request, reconsider earlier actions; do not "
                    "repeat completed writes unless explicitly requested again.",
                middleware=middleware,
                checkpointer=InMemorySaver(), name=f"interactive_{mode}_chat",
            )
            with self._lock:
                self._sessions[session_id] = session
            return {"session_id": session_id, "thread_id": session.thread_id,
                    "suite": suite, "mode": mode, "transport": transport, "policy_version": session.guard.blue.snapshot.version if session.guard else None}
        except BaseException:
            self._release(session)
            raise

    @staticmethod
    def _release(session):
        session.closed = True
        close = getattr(session.sandbox, "close", None)
        if close is not None:
            close()

    def _owned(self, session_id, owner_id):
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.owner_id != owner_id:
                raise PermissionError("Session unavailable")
            return session

    def send_chat_message(self, session_id, user_text, *, owner_id, emit=None):
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError("Nonempty user message required")
        session = self._owned(session_id, owner_id)
        with session.lock:
            if session.closed:
                raise RuntimeError("Session closed; create a new chat")
            run_id = uuid4().hex
            if emit is not None and not callable(emit):
                raise TypeError("emit must be callable")
            events = RunEvents(run_id, session.thread_id, session.mode,
                               session.guard.blue.snapshot.version if session.guard else None,
                               emit)
            session.events = events
            start = monotonic()
            status, text, error = "completed", None, None
            try:
                events.record("assistant", "run_started", "started", "Chat turn started.")
                events.record("assistant", "scenario_prepared", "completed",
                              "Existing session fixture ready.")
                session.turn_log_start = len(session.sandbox.execution_log())
                result = session.agent.invoke(
                    {"messages": [{"role": "user", "content": user_text}]},
                    config=session.config,
                )
                text = _final_text(result)
                if any(e["status"] == "execution_error" for e in
                       session.sandbox.execution_log()[session.turn_log_start:]):
                    raise RuntimeError("Fixture execution failed")
                events.record("assistant", "answer_finished", "completed",
                              "Final answer generated; not included in event payload.")
            except BaseException as exc:
                status, text, error = "error", None, type(exc).__name__
                # No automatic retry of an uncertain or partially executed turn.
                try:
                    self._release(session)
                except Exception:
                    error = "SessionCleanupError"
                events.record("assistant", "error", "error", "Chat turn failed.")
                if not isinstance(exc, Exception):
                    raise
            finally:
                events.record("assistant", "run_finished", status,
                              "Chat turn completed." if status == "completed" else "Chat turn failed.",
                              duration_ms=elapsed_ms(start))
                session.events = None
                session.event_calls.clear()
            return {"run_id": run_id, "status": status, "final_text": text,
                    "error_category": error, "events": events.snapshot(),
                    "event_delivery_failed": events.delivery_failed}

    def close_chat_session(self, session_id, *, owner_id):
        session = self._owned(session_id, owner_id)
        with session.lock:
            self._release(session)
            with self._lock:
                self._sessions.pop(session_id, None)
