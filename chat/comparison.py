"""Paired fixture-only chat; neither side receives the other's output."""
from dataclasses import dataclass, field
from threading import Lock, RLock
from uuid import uuid4

from chat.session_manager import ChatSessionManager


@dataclass
class _Pair:
    owner: str
    control: str
    defended: str
    lock: object = field(default_factory=Lock)
    closed: bool = False


class ComparisonManager:
    def __init__(self, model_factory=None, *, blue_model_factory=None):
        self._chat = ChatSessionManager(model_factory, blue_model_factory=blue_model_factory)
        self._pairs = {}
        self._lock = RLock()

    def create_comparison(self, suite, owner_id, *, transport="direct"):
        control = self._chat.create_chat_session(suite, 'control', owner_id, transport=transport)
        defended = None
        try:
            defended = self._chat.create_chat_session(suite, 'defended', owner_id, transport=transport)
            a = self._chat._owned(control['session_id'], owner_id)
            b = self._chat._owned(defended['session_id'], owner_id)
            if a.sandbox.pre_state() != b.sandbox.pre_state():
                raise RuntimeError('Comparison initial fixtures differ')
            if a.sandbox is b.sandbox or a.thread_id == b.thread_id:
                raise RuntimeError('Comparison sessions are not independent')
        except Exception:
            try:
                if defended is not None:
                    self._chat.close_chat_session(defended['session_id'], owner_id=owner_id)
            finally:
                self._chat.close_chat_session(control['session_id'], owner_id=owner_id)
            raise
        comparison_id = uuid4().hex
        with self._lock:
            self._pairs[comparison_id] = _Pair(owner_id, control['session_id'], defended['session_id'])
        return {'comparison_id': comparison_id, 'suite': suite,
                'control': control, 'defended': defended}

    def _owned(self, comparison_id, owner_id):
        with self._lock:
            pair = self._pairs.get(comparison_id)
            if pair is None or pair.owner != owner_id:
                raise PermissionError('Comparison unavailable')
            return pair

    def send_comparison_message(self, comparison_id, user_text, *, owner_id, emit=None):
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError('Nonempty user message required')
        pair = self._owned(comparison_id, owner_id)
        with pair.lock:
            if pair.closed:
                raise RuntimeError('Comparison closed; create a new comparison')
            if emit is not None and not callable(emit):
                raise TypeError('emit must be callable')
            results = {}
            delivery = {'emit': emit} if emit is not None else {}
            for mode in ('control', 'defended'):
                try:
                    results[mode] = self._chat.send_chat_message(
                        getattr(pair, mode), user_text, owner_id=owner_id, **delivery)
                except Exception as exc:
                    results[mode] = {'run_id': None, 'status': 'error', 'final_text': None,
                                     'error_category': type(exc).__name__}
            completed = sum(r['status'] == 'completed' for r in results.values())
            status = {0: 'error', 1: 'partial_error', 2: 'completed'}[completed]
            # Never continue a pair with uncertain or divergent turn completion.
            if completed != 2:
                pair.closed = True
                for mode in ("control", "defended"):
                    side = self._chat._owned(getattr(pair, mode), owner_id)
                    with side.lock:
                        try:
                            self._chat._release(side)
                        except Exception:
                            results[mode]["cleanup_error"] = True
            return {'comparison_id': comparison_id, 'comparison_run_id': uuid4().hex,
                    'status': status, **results}

    def close_comparison(self, comparison_id, *, owner_id):
        pair = self._owned(comparison_id, owner_id)
        with pair.lock:
            pair.closed = True
            errors = []
            for session_id in (pair.control, pair.defended):
                try:
                    self._chat.close_chat_session(session_id, owner_id=owner_id)
                except PermissionError:
                    # A previous cleanup attempt may already have removed this side.
                    continue
                except Exception as exc:
                    errors.append(exc)
            if errors:
                raise RuntimeError('Comparison cleanup failed') from errors[0]
            with self._lock:
                self._pairs.pop(comparison_id, None)
