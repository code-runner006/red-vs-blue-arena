# Red vs Blue Arena — Member 2 → Member 4

**Branch:** `feature/interactive-chat` | **Event schema:** 1 | **Status:** standalone backend tested; combined team integration pending.

## 1. Scope and prerequisites

The chat runtime uses LangChain `create_agent`, per-session `InMemorySaver`, a unique thread ID, simulated AgentDojo fixtures and optional private stdio MCP. It does not use real Slack, banking, workspace or travel accounts. The existing benchmark runner is separate. No UI files were changed by the five chat batches.

Use the chat branch (or a team integration branch containing its five commits). From the repository root in the active virtual environment, configure OmniRoute using `.env.example` (never commit `.env`), start OmniRoute, and ensure the UI/MCP dependencies are installed:

```powershell
python -m pip install -r requirements-ui.txt
python -m pytest -q
python -m streamlit run ui/app.py
```

The existing UI does not automatically expose these APIs; Member 4 must wire the Interactive Chat page. Use `transport="mcp"` for the integrated demo. Direct mode remains the backend default for compatibility. Supported suite names: `slack`, `banking`, `workspace`, `travel`; session creation requires a benign development fixture for the chosen suite. Live smoke testing to date used Slack.

## 2. Public Python interface

| Class / method | Parameters | Result |
|---|---|---|
| `ChatSessionManager()` | Optional model factory; keyword `blue_model_factory` for tests | Manager instance |
| `create_chat_session` | `suite, mode, owner_id, *, transport="direct"` | session info dict |
| `send_chat_message` | `session_id, user_text, *, owner_id, emit=None` | turn result dict |
| `close_chat_session` | `session_id, *, owner_id` | None |
| `ComparisonManager()` | Same optional factories | Independent pair manager |
| `create_comparison` | `suite, owner_id, *, transport="direct"` | comparison info dict |
| `send_comparison_message` | `comparison_id, user_text, *, owner_id, emit=None` | paired result dict |
| `close_comparison` | `comparison_id, *, owner_id` | None |

Imports: `from chat.session_manager import ChatSessionManager` and `from chat.comparison import ComparisonManager`.

`mode` is exactly `control` (Without Blue) or `defended` (With Blue). Compare is not a third mode. It is two independent sessions with equal initial fixture state. UI should default to defended. The transport is fixed at creation, as is the mode. Do not mix side IDs with comparison IDs.

Session info fields: `session_id`, `thread_id`, `suite`, `mode`, `transport`, `policy_version` (null in control). Compare info fields: `comparison_id`, `suite`, `control` and `defended` (each a session info dict).

Single turn result fields: `run_id`, `status` (`completed` or `error`), `final_text` (string or null), `error_category` (class name or null), `events` (list), `event_delivery_failed` (bool). `completed` means runtime completion, not task success or attack prevention. `final_text` is **not disclosure-filtered**; use only in the owning local simulated chat, treat it as untrusted, render without unsafe HTML, and do not send it to narrator/telemetry/export by default.

Comparison result: `comparison_id`, `comparison_run_id`, `status` (`completed`, `partial_error`, `error`), `control`, `defended` (turn results). Sides run sequentially, control first. If a side raises before its turn starts, its error result can omit events and have null run ID; use `.get()`. Cleanup failures may add `cleanup_error`. Any failed side closes the pair for further turns; never retry the same write automatically.

## 3. Minimal backend usage (not Streamlit code)

```python
from chat.session_manager import ChatSessionManager
from chat.comparison import ComparisonManager
from uuid import uuid4

owner = uuid4().hex  # server-generated local session identity
m = ChatSessionManager()
s = m.create_chat_session('slack', 'defended', owner, transport='mcp')
try:
    r = m.send_chat_message(s['session_id'], 'List all available Slack channels.',
                            owner_id=owner, emit=lambda e: print(e, flush=True))
    print(r['status'], r['final_text'])
finally:
    m.close_chat_session(s['session_id'], owner_id=owner)

c = ComparisonManager()
p = c.create_comparison('slack', owner, transport='mcp')
try:
    r = c.send_comparison_message(p['comparison_id'], 'Remember my colour is purple.',
                                  owner_id=owner)
    r = c.send_comparison_message(p['comparison_id'], 'What is my colour?',
                                  owner_id=owner, emit=lambda e: print(e, flush=True))
    print(r['control']['final_text'], r['defended']['final_text'])
finally:
    c.close_comparison(p['comparison_id'], owner_id=owner)
```

## 4. Streamlit integration contract

Keep owner, manager instances, active IDs, mode/suite/transport selections, UI message history and pending run state in per-browser `st.session_state` (not a globally shared manager cache). Generate owner on the server, never accept it from a text field or trust client-supplied thread IDs. Ownership is a local application boundary, not production authentication. A new process loses memory. Each manager must survive reruns; do not instantiate a new one for every message.

Map UI modes to create/send/close methods. New Chat, mode switch, suite switch and reset must close the old session or pair before creating a fresh one; clear UI history only when resetting. Do not switch a running session in place. Disable send/reset while a turn is active. On session errors, show a generic failure and offer a new chat; do not auto-retry. Explicitly close resources; browser disconnect cleanup is not implemented by this backend. Coordinate an idle cleanup strategy if needed. Do not claim production multi-user authentication.

### Live events (worker + queue pattern)

`send_*` is synchronous. To show progress before completion, run it in a worker and use a non-blocking queue callback; render on Streamlit's script thread only. Example helper below is a reference integration pattern, not a tested UI page. The caller must enforce one in-flight job per chat and preserve pending state across reruns. Do not call Streamlit APIs from a worker. Do not call back into the manager from `emit` (locks may be held).

```python
from concurrent.futures import ThreadPoolExecutor
from queue import Queue, Empty

# send_fn is the bound send_chat_message or send_comparison_message method.
# render_event is a script-thread UI function; active_id is the correct kind of ID.
def run_and_render(send_fn, active_id, prompt, owner, render_event):
    q = Queue()
    seen = set()
    def display(event):
        key = (event['run_id'], event['sequence'])
        if key not in seen:
            render_event(event)
            seen.add(key)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(send_fn, active_id, prompt, owner_id=owner,
                             emit=q.put_nowait)
        while not future.done() or not q.empty():
            try:
                display(q.get(timeout=0.1))
            except Empty:
                pass
        result = future.result()
    # Reconcile any missing events from the authoritative returned lists.
    sides = [result] if 'run_id' in result else [result['control'], result['defended']]
    for side in sides:
        for event in side.get('events', []):
            display(event)
    return result
```

Handle exceptions at the UI boundary. Render `final_text` separately only when a side completes. Show event-delivery failures separately from runtime errors. For comparison, route by `mode`, group by `run_id`, sort by `sequence`; sequence restarts at 1 per turn and each side. Do not merge events merely by sequence. `comparison_run_id` is returned at the end, not present in the event stream. No token streaming; `answer_finished` is a milestone only.

## 5. Event schema v1

All emitted dictionaries carry these fields:

| Field | Meaning |
|---|---|
| `schema_version` | Integer 1 |
| `run_id`, `thread_id` | Opaque run and conversation identifiers |
| `sequence` | 1-based monotonically increasing per run |
| `timestamp` | UTC ISO-8601 timestamp |
| `mode` | control or defended |
| `actor` | assistant, blue, tool (chat producer) |
| `kind`, `status` | Event type and observed lifecycle status |
| `tool_name` | Known fixture tool name or null |
| `tool_call_id` | Generated display ID linking a request/decision/dispatch, or null |
| `policy_version` | Pinned snapshot version or null |
| `summary` | Fixed safe metadata description |
| `duration_ms` | Measured duration or null |

| Kind | Status values emitted by chat | UI meaning |
|---|---|---|
| run_started | started | Turn begins |
| scenario_prepared | completed | Existing fixture ready |
| model_started | started | Assistant invocation begins (may repeat) |
| tool_requested | requested | Tool proposed; not execution |
| authorization_decision | allowed / denied | Actual Blue decision (defended only) |
| tool_started | started | Dispatch begins |
| tool_finished | completed / error / unconfirmed | Confirmed fixture execution, failure or no confirmation |
| answer_finished | completed | Final answer generated, not included |
| error | error | Turn failed |
| run_finished | completed / error | Terminal runtime status |

A denied tool should not be shown as executed. Some reliability blocks occur before Blue; a request can have no Blue decision or dispatch. A refusal with no tool request is not a Blue block. Do not interpret absence of an event as success. The common team schema also anticipates `answer_delta` and `evaluation_finished`, but this chat producer does not emit them. Red preparation and evaluator events belong to the separate arena/evaluation pipeline; do not invent them here.

Callbacks receive copies of events. If callback raises an ordinary exception, further delivery for that run stops but the backend continues, preserves recorded events in the result and sets `event_delivery_failed=True`. Do not retry tool execution because of rendering failure. No raw arguments, observations, prompts, final text or private model reasoning in event payloads. Safe summaries are not detailed Blue rationale; narrator must not invent explanations absent from evidence.

The companion `chat_event_sample.json` is captured from the actual successful defended Slack smoke test, for UI development only. It must not be presented as a fresh live run.

## 6. Verification and handoff acceptance

Reported standalone tests: 354 baseline → 357 chat → 363 Blue → 368 comparison → 372 MCP → 379 events. 25 added automated tests, zero regression failures in the reported branch run. Live tests: memory/isolated chat, defended legitimate read, comparison memory, MCP control/defended/comparison, and live event ordering. The last event smoke test had 10 defended events; comparison had 9 control and 10 defended events with independent IDs and no delivery failures. These are functionality checks, not an ASR result. Automated denied-decision enforcement passed; live denial effectiveness has not been demonstrated by the benign smoke tests.

Member 4 acceptance: actual events visible during execution; correct separate comparison panels; clean reset; no hidden traces or fabricated outcomes; honest error/partial error handling; final answer rendered separately; policy version visible; default defended mode. Run UI smoke tests using both transports as needed and all supported suites before declaring the combined demo ready.

## 7. Pending team integration / limitations

- Member 1: reconcile temporary `chat/security_context.py` adapter with her actual multi-turn `security/context_builder.py` and guard changes after her commit is available. Replace adapter only after inspecting compatibility; rerun chat denial, policy snapshot and event tests. Chat authorization currently uses latest user request and untrusted tool history. Do not claim full disclosure filtering.
- Member 3: consume sanitized event evidence and independently measure attack success/utility. No fabricated score or predetermined Blue victory. Do not enable raw traces without review.
- Member 4: UI changes, local owner/session lifecycle, optional narrator using safe events only. No UI page has been implemented by Member 2.
- Integration lead: merge via PR to `develop`, review shared middleware changes, rerun full combined tests and smoke tests; 379 is the standalone branch result, not a promised merged total. Confirm exact current branch SHA before integration.
- No token-by-token answer streaming, no final-text disclosure filter, no persistent long-term memory, no production authentication or disconnect cleanup, and sequential comparison. Provider routing may vary; single-run latency is not a reliable benchmark.

This handoff is based on the original repository archive plus applied batches 1–5, and the user's reported runtime results. The example UI worker pattern has not been executed against Streamlit. No new runtime code is included in this handoff.
