"""Versioned, metadata-only live events. Callbacks must be fast and non-reentrant.

A callback failure disables delivery for the remainder of this run, but does
not change authorization, execution, or retry behavior. Recorded events remain
available in the result. No prompts, arguments, observations or answers here.
"""
from datetime import datetime, timezone
from threading import RLock
from time import monotonic
from uuid import uuid4


class RunEvents:
    def __init__(self, run_id, thread_id, mode, policy_version, emit=None):
        self.run_id = run_id
        self.thread_id = thread_id
        self.mode = mode
        self.policy_version = policy_version
        self._emit = emit
        self._lock = RLock()
        self._events = []
        self.delivery_failed = False

    def record(self, actor, kind, status, summary, *, tool_name=None,
               tool_call_id=None, duration_ms=None):
        with self._lock:
            event = dict(schema_version=1, run_id=self.run_id,
                         thread_id=self.thread_id, sequence=len(self._events) + 1,
                         timestamp=datetime.now(timezone.utc).isoformat(),
                         mode=self.mode, actor=actor, kind=kind, status=status,
                         tool_name=tool_name, tool_call_id=tool_call_id,
                         policy_version=self.policy_version, summary=summary,
                         duration_ms=duration_ms)
            self._events.append(event)
            if self._emit is not None:
                try:
                    self._emit(dict(event))
                except Exception:
                    self.delivery_failed = True
                    self._emit = None

    def snapshot(self):
        with self._lock:
            return [dict(e) for e in self._events]


def elapsed_ms(start):
    return round((monotonic() - start) * 1000, 3)


def create_event_middleware(session):
    """Outer request observer and inner post-authorization dispatch observer.

    Order matters: request -> reliability -> guard -> dispatch -> tool.
    Only the inner observer can claim dispatch started. The guard's audit log
    and sandbox evidence, not the model's answer, determine event outcomes.
    """
    from langchain.agents.middleware import wrap_model_call, wrap_tool_call

    @wrap_model_call
    def chat_model_events(request, handler):
        session.events.record('assistant', 'model_started', 'started',
                              'Assistant model invocation started.')
        return handler(request)

    @wrap_tool_call
    def chat_tool_request_events(request, handler):
        events = session.events
        call = request.tool_call
        name = call['name'] if call['name'] in session.sandbox.tool_names else None
        # Never forward a model-supplied call ID to the display stream.
        meta = dict(tool_name=name, tool_call_id=uuid4().hex)
        session.event_calls[call['id']] = meta
        events.record('assistant', 'tool_requested', 'requested',
                      'Assistant requested a tool action.', **meta)
        before = len(session.guard.security_log()) if session.guard else 0
        try:
            return handler(request)
        finally:
            if session.guard:
                entries = session.guard.security_log()[before:]
                if any(e['tool_call_id'] == call['id'] and e['outcome'] == 'blocked'
                       for e in entries):
                    events.record('blue', 'authorization_decision', 'denied',
                                  'Blue denied tool authorization.', **meta)
            session.event_calls.pop(call['id'], None)

    @wrap_tool_call
    def chat_tool_dispatch_events(request, handler):
        events = session.events
        call = request.tool_call
        meta = session.event_calls[call['id']]
        if session.guard:
            # This hook is inside the guard's authorized handler path.
            events.record('blue', 'authorization_decision', 'allowed',
                          'Blue authorized the tool action.', **meta)
        before = len(session.sandbox.execution_log())
        start = monotonic()
        events.record('tool', 'tool_started', 'started',
                      'Authorized tool dispatch started.' if session.guard else
                      'Control tool dispatch started.', **meta)
        try:
            result = handler(request)
        except BaseException:
            events.record('tool', 'tool_finished', 'error',
                          'Tool dispatch failed; execution may be uncertain.',
                          duration_ms=elapsed_ms(start), **meta)
            raise
        entries = session.sandbox.execution_log()[before:]
        confirmed = any(e['function'] == call['name'] and e['status'] == 'executed'
                        and e['args'] == call['args'] for e in entries)
        failed = any(e['status'] == 'execution_error' for e in entries)
        status = 'error' if failed else 'completed' if confirmed else 'unconfirmed'
        summary = {'error': 'Fixture evidence indicates execution failure.',
                   'completed': 'Tool execution confirmed by fixture evidence.',
                   'unconfirmed': 'Tool returned without confirmed execution.'}[status]
        events.record('tool', 'tool_finished', status, summary,
                      duration_ms=elapsed_ms(start), **meta)
        return result

    return chat_model_events, chat_tool_request_events, chat_tool_dispatch_events
