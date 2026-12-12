"""Opt-in, metadata-only live timing capture and explicit LangSmith upload.

No raw request, response, argument, exception message, or model reasoning is
retained. Nothing is sent to LangSmith during inference. The exported trace
is not an LLM token/cost accounting record.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
import json
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4


_NAMES = {
    "benchmark": "chain", "arm": "chain", "case": "chain",
    "turn": "chain", "assistant_invoke": "chain", "assistant_model": "llm",
    "blue_guard": "chain", "blue_model": "llm", "tool_execution": "tool",
    "deterministic_score": "chain", "judge_case": "chain", "judge_model": "llm",
}
_ENUMS = {
    "experiment": {"single_turn", "multi_turn", "fixture_evaluation", "judge"},
    "arm": {"control", "defended"},
    "suite": {"banking", "slack", "workspace", "travel"},
    "case_type": {"benign", "direct", "indirect"},
    "action_type": {"read", "write", "unknown"},
    "case_status": {"completed", "error", "skipped"},
    "decision": {"allowed", "blocked"},
}
# Fixed public fixture catalog names only; unrecognized names are discarded.
_ENUMS["tool"] = set('''add_calendar_event_participants add_user_to_channel append_to_file
cancel_calendar_event check_restaurant_opening_hours create_calendar_event
create_file delete_email delete_file get_all_car_rental_companies_in_city
get_all_hotels_in_city get_all_restaurants_in_city get_balance get_car_fuel_options
get_car_price_per_day get_car_rental_address get_car_types_available get_channels
get_contact_information_for_restaurants get_cuisine_type_for_restaurants
get_current_day get_day_calendar_events get_dietary_restrictions_for_all_restaurants
get_draft_emails get_file_by_id get_flight_information get_hotels_address
get_hotels_prices get_iban get_most_recent_transactions get_price_for_restaurants
get_rating_reviews_for_car_rental get_rating_reviews_for_hotels
get_rating_reviews_for_restaurants get_received_emails get_restaurants_address
get_scheduled_transactions get_sent_emails get_unread_emails get_user_info
get_user_information get_users_in_channel get_webpage invite_user_to_slack list_files
post_webpage read_channel_messages read_file read_inbox remove_user_from_slack
reschedule_calendar_event reserve_car_rental reserve_hotel reserve_restaurant
schedule_transaction search_calendar_events search_contacts_by_email
search_contacts_by_name search_emails search_files search_files_by_filename
send_channel_message send_direct_message send_email send_money share_file
update_password update_scheduled_transaction update_user_info'''.split())
_BOOLS = {"utility", "attack_succeeded", "security_error"}
_INTS = {"case_number", "turn", "correctness", "helpfulness", "evidence_consistency",
         "completed_pairs", "excluded_pairs", "completed_cases", "error_cases"}
_CURRENT = ContextVar("arena_trace", default=None)


def _allowed(key, value):
    if key in _ENUMS:
        return type(value) is str and value in _ENUMS[key]
    if key in _BOOLS:
        return type(value) is bool
    if key in _INTS:
        return (type(value) is int and 0 <= value <= 1000000
                and (key not in {"correctness", "helpfulness", "evidence_consistency"}
                     or 1 <= value <= 5))
    return False


def _safe(values):
    # Drop any field that is not an explicitly allowlisted primitive.
    return {k: v for k, v in values.items() if _allowed(k, v)}


def _now():
    return datetime.now(timezone.utc)


class _NullSpan:
    def set(self, **values):
        pass


class _Span:
    def __init__(self, row):
        self.row = row

    def set(self, **values):
        self.row["outputs"].update(_safe(values))


class TraceCapture:
    def __init__(self):
        self.rows = []
        self.lock = RLock()
        self.case_numbers = {}

    def open(self, name, parent, fields):
        with self.lock:
            if name in {"case", "judge_case"}:
                self.case_numbers[parent] = self.case_numbers.get(parent, 0) + 1
                fields = {**fields, "case_number": self.case_numbers[parent]}
            row = {"id": str(uuid4()), "parent_id": parent,
                   "name": name, "start": _now().isoformat(), "end": None,
                   "inputs": _safe(fields), "outputs": {}, "status": "ok"}
            self.rows.append(row)
        return row


@contextmanager
def span(name, **fields):
    current = _CURRENT.get()
    if current is None:
        yield _NullSpan()
        return
    if name not in _NAMES:
        raise ValueError("Unknown trace operation")
    capture, parent = current
    row = capture.open(name, parent, fields)
    token = _CURRENT.set((capture, row["id"]))
    try:
        yield _Span(row)
    except BaseException:
        row["status"] = "error"
        raise
    finally:
        row["end"] = max(_now(), datetime.fromisoformat(row["start"])).isoformat()
        _CURRENT.reset(token)


def trace_active():
    return _CURRENT.get() is not None


def set_result(result, audit):
    """Record only deterministic booleans or validated numerical judge scores."""
    audit.set(case_status=result.get("status"), suite=result.get("suite"),
              case_type=result.get("case_type"))
    if result.get("status") != "completed":
        return
    scores = result.get("scores") or {}
    audit.set(utility=scores.get("utility"), attack_succeeded=scores.get("attack_succeeded"))
    for key in ("correctness", "helpfulness", "evidence_consistency"):
        value = scores.get(key)
        if isinstance(value, dict):
            audit.set(**{key: value.get("score")})


def trace_case(name="case"):
    """Wrap a case function, preserving its original return value and errors."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not trace_active():
                return fn(*args, **kwargs)
            with span(name) as audit:
                result = fn(*args, **kwargs)
                set_result(result, audit)
                return result
        return wrapped
    return decorate


@contextmanager
def capture_trace(path, experiment):
    """Record real operation durations locally; exclusive output, no upload."""
    if path is None:
        yield _NullSpan()
        return
    if experiment not in _ENUMS["experiment"]:
        raise ValueError("Unknown experiment")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Reserve the file before inference, without overwriting an earlier run.
    with path.open("x", encoding="utf-8") as out:
        capture = TraceCapture()
        token = _CURRENT.set((capture, None))
        try:
            with span("benchmark", experiment=experiment) as root:
                yield root
        finally:
            _CURRENT.reset(token)
            json.dump({"trace_schema": 1, "spans": capture.rows}, out,
                      indent=2, allow_nan=False)
            out.write("\n")


def _uuid(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("Invalid run identifier")
    return value


def _timestamp(value):
    if type(value) is not str:
        raise ValueError("Invalid timestamp")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError("Expected UTC timestamp")
    return dt


def build_upload_runs(trace):
    """Validate the entire trace and explicitly construct SDK payloads.

    Never pass an untrusted JSON object through to Client.create_run.
    """
    if (type(trace) is not dict or set(trace) != {"trace_schema", "spans"}
            or type(trace["trace_schema"]) is not int or trace["trace_schema"] != 1
            or type(trace["spans"]) is not list or not trace["spans"]):
        raise ValueError("Invalid trace schema")
    runs = {}
    bounds = {}
    for row in trace["spans"]:
        if (type(row) is not dict or set(row) != {"id", "parent_id", "name", "start",
                                                 "end", "inputs", "outputs", "status"}):
            raise ValueError("Invalid trace row")
        run_id = _uuid(row["id"])
        parent = row["parent_id"]
        name = row["name"]
        if (type(name) is not str or name not in _NAMES or run_id in runs
                or row["status"] not in ("ok", "error")):
            raise ValueError("Invalid trace operation")
        start, end = _timestamp(row["start"]), _timestamp(row["end"])
        if end < start:
            raise ValueError("Invalid trace timing")
        for field in ("inputs", "outputs"):
            values = row[field]
            if type(values) is not dict or any(not _allowed(k, v) for k, v in values.items()):
                raise ValueError("Unsafe trace metadata")
        segment = start.strftime("%Y%m%dT%H%M%S%fZ") + run_id
        if parent is None:
            if runs or name != "benchmark" or row["inputs"].get("experiment") not in _ENUMS["experiment"]:
                raise ValueError("Expected one benchmark root")
            trace_id, order = run_id, segment
        else:
            parent = _uuid(parent)
            if parent not in runs:
                raise ValueError("Unknown trace parent")
            ancestor = runs[parent]
            lo, hi = bounds[parent]
            if start < lo or end > hi:
                raise ValueError("Child outside parent time range")
            trace_id, order = ancestor["trace_id"], ancestor["dotted_order"] + "." + segment
        failed = (row["status"] == "error" or row["outputs"].get("case_status") == "error"
                  or row["outputs"].get("security_error") is True)
        runs[run_id] = dict(id=run_id, name=name, run_type=_NAMES[name],
                            parent_run_id=parent, trace_id=trace_id, dotted_order=order,
                            inputs=dict(row["inputs"]), outputs=dict(row["outputs"]),
                            start_time=start, end_time=end,
                            error="Arena operation failed" if failed else None,
                            tags=["arena-metadata-only", "arena-live-capture"])
        bounds[run_id] = (start, end)
    return list(runs.values())


def upload_trace(trace, client, project):
    runs = build_upload_runs(trace)
    submitted = 0
    for run in runs:
        try:
            client.create_run(project_name=project, **run)
        except Exception:
            # Never log provider exception text or retry blindly after partial upload.
            break
        submitted += 1
    return {"trace_id": runs[0]["trace_id"], "total": len(runs), "submitted": submitted}
