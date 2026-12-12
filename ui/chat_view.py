"""Local fixture chat UI; managers and jobs are owned by the browser session."""

from concurrent.futures import ThreadPoolExecutor
from queue import Queue, Empty
from uuid import uuid4

import streamlit as st

from chat.session_manager import ChatSessionManager
from chat.comparison import ComparisonManager
from ui.event_views import merge_events, render_events
from ui.theme import heading, actor_title
from ui.narrator import narration_panel, event_summary


KEY = "arena_chat_ui"

MODES = {
    "With Blue": "defended",
    "Without Blue": "control",
    "Compare": "compare",
}


def state():
    if KEY not in st.session_state:
        st.session_state[KEY] = dict(
            owner=uuid4().hex,
            single=ChatSessionManager(),
            pair=ComparisonManager(),
            info=None,
            config=None,
            history=[],
            job=None,
            failed=False,
        )

    return st.session_state[KEY]


def close_current(s):
    if s["job"] is not None:
        raise RuntimeError("A turn is running")

    info = s["info"]

    if info is not None:
        if "comparison_id" in info:
            s["pair"].close_comparison(
                info["comparison_id"],
                owner_id=s["owner"],
            )
        else:
            s["single"].close_chat_session(
                info["session_id"],
                owner_id=s["owner"],
            )

    s.update(
        info=None,
        config=None,
        history=[],
        failed=False,
    )


def start_session(s, config):
    suite, mode, transport = config

    if mode == "compare":
        info = s["pair"].create_comparison(
            suite,
            s["owner"],
            transport=transport,
        )
    else:
        info = s["single"].create_chat_session(
            suite,
            mode,
            s["owner"],
            transport=transport,
        )

    s.update(
        info=info,
        config=config,
        failed=False,
    )


def begin_turn(s, prompt):
    if s["job"] is not None or s["failed"] or s["info"] is None:
        raise RuntimeError("Chat unavailable")

    info = s["info"]

    if "comparison_id" in info:
        send = s["pair"].send_comparison_message
        active_id = info["comparison_id"]
    else:
        send = s["single"].send_chat_message
        active_id = info["session_id"]

    queue = Queue()
    pool = ThreadPoolExecutor(max_workers=1)

    try:
        future = pool.submit(
            send,
            active_id,
            prompt,
            owner_id=s["owner"],
            emit=queue.put_nowait,
        )

    except Exception:
        pool.shutdown(wait=False)
        raise

    s["job"] = dict(
        prompt=prompt,
        queue=queue,
        pool=pool,
        future=future,
        events=[],
    )


def result_sides(result, mode):
    if mode == "compare":
        return [
            (m, result.get(m) or {})
            for m in ("control", "defended")
        ]

    return [(mode, result)]


def display_turn(turn, mode):
    with st.chat_message("user"):
        st.text(turn["prompt"])

    if turn.get("exception"):
        st.error(
            "Turn failed. Start a new chat; "
            "the action was not retried."
        )

    result = turn.get("result") or {}
    sides = result_sides(result, mode)

    columns = (
        st.columns(2)
        if mode == "compare"
        else [st.container()]
    )

    for col, (side, outcome) in zip(columns, sides):
        with col, st.container(border=True):
            st.markdown(
                ":blue[**With Blue**]"
                if side == "defended"
                else ":red[**Without Blue**]"
            )

            with st.expander("Execution activity"):
                render_events(turn["events"], side)

            if outcome.get("status") == "completed" and str(outcome.get("final_text", "")).startswith("Model call limits exceeded:"):
                st.warning("Execution budget exhausted. Task completion is not established.")
            elif outcome.get("status") == "completed":
                st.markdown(
                    outcome.get("final_text") or "(Empty answer)",
                    unsafe_allow_html=False,
                )

                st.caption(
                    "Runtime completed; task success is "
                    "not independently scored in chat."
                )

            elif outcome.get("status") == "error":
                category = outcome.get("error_category") or "UnknownError"

                st.error(
                    f"This side failed ({category}). "
                    "Start a new chat."
                )

            if outcome.get("run_id"):
                narration_panel(event_summary(turn["events"], side, outcome), 'chat:'+outcome['run_id'])
            if outcome.get("event_delivery_failed"):
                st.warning(
                    "Live event delivery was incomplete; "
                    "recorded events are shown."
                )

            if outcome.get("cleanup_error"):
                st.warning(
                    "Backend cleanup reported an error."
                )


def finish_job(s):
    job = s["job"]
    mode = s["config"][1]

    st.subheader("Live execution")

    if mode == "compare":
        st.caption(
            "Control runs first, then defended. "
            "These are independent environments."
        )

    panel = st.empty()

    def refresh():
        with panel.container():
            cols = (
                st.columns(2)
                if mode == "compare"
                else [st.container()]
            )

            modes = (
                ("control", "defended")
                if mode == "compare"
                else (mode,)
            )

            for col, side in zip(cols, modes):
                with col:
                    st.markdown(
                        ":blue[**With Blue**]"
                        if side == "defended"
                        else ":red[**Without Blue**]"
                    )

                    render_events(job["events"], side)

    refresh()

    future = job["future"]
    queue = job["queue"]

    while not future.done() or not queue.empty():
        try:
            event = queue.get(timeout=0.1)

        except Empty:
            continue

        merge_events(job["events"], [event])
        refresh()

    turn = dict(
        prompt=job["prompt"],
        events=job["events"],
        result=None,
        exception=False,
    )

    try:
        result = future.result()
        turn["result"] = result

        for _, side in result_sides(result, mode):
            merge_events(
                turn["events"],
                side.get("events", []),
            )

        s["failed"] = result.get("status") != "completed"

    except Exception:
        turn["exception"] = True
        s["failed"] = True

    finally:
        job["pool"].shutdown(wait=False)
        s["history"].append(turn)
        s["job"] = None

    st.rerun()


def chat_page():
    heading("Interactive Security Lab", "Compare independent Assistant sessions and inspect actual tool activity.", "CHAT / LIVE EXECUTION")

    st.caption(
        "Talk to an AI Assistant in isolated, simulated environments. "
        "No real accounts are connected."
    )

    s = state()
    busy = s["job"] is not None

    a, b, c = st.columns(3)

    with a:
        label = st.radio(
            "Security mode",
            list(MODES),
            horizontal=True,
            key="chat_mode",
            disabled=busy,
        )

    with b:
        suite = st.selectbox(
            "Environment",
            ["slack", "banking", "workspace", "travel"],
            key="chat_suite",
            disabled=busy,
        )

    with c:
        transport = st.radio(
            "Transport",
            ["mcp", "direct"],
            horizontal=True,
            key="chat_transport",
            disabled=busy,
        )

    config = (suite, MODES[label], transport)

    if config[1] != "defended":
        st.warning(
            "Control mode has no independent Blue authorization. "
            "All tools remain simulated."
        )

    st.caption(
        "Live activity is streamed; final answers appear "
        "when generated. Final text is not disclosure-filtered."
    )

    reset = st.button(
        "New chat / reset",
        disabled=busy,
    )

    if not busy and (
        reset
        or (
            s["info"] is not None
            and s["config"] != config
        )
    ):
        try:
            close_current(s)

        except Exception as exc:
            s["failed"] = True

            st.error(
                f"Could not close the previous session "
                f"({type(exc).__name__}). Retry reset."
            )

            return

        st.rerun()

    if s["info"] is None and not busy:
        if st.button("Start conversation", type="primary"):
            try:
                with st.spinner("Preparing isolated environment..."):
                    start_session(s, config)

            except Exception as exc:
                st.error(
                    f"Could not create chat: "
                    f"{type(exc).__name__}."
                )

                return

            # Immediately refresh the interface after creation.
            st.rerun()

        else:
            st.info(
                "Start a conversation to use "
                "the selected environment."
            )

            return

    info = s["info"]

    if info:
        with st.expander("Session details"):
            sides = (
                [info["control"], info["defended"]]
                if "comparison_id" in info
                else [info]
            )

            for side in sides:
                st.text(
                    f"{side['mode']} | "
                    f"thread {side['thread_id']} | "
                    f"policy "
                    f"{side.get('policy_version') or 'not applicable'}"
                )

    mode = s["config"][1]

    for turn in s["history"]:
        display_turn(turn, mode)

    if busy:
        with st.chat_message("user"):
            st.text(s["job"]["prompt"])

        finish_job(s)
        return

    if s["failed"]:
        st.warning(
            "This conversation cannot continue safely. "
            "Use New chat / reset."
        )

        return

    prompt = st.chat_input(
        "Enter your message...",
        key="arena_chat_input",
    )

    if prompt and prompt.strip():
        try:
            begin_turn(s, prompt)

        except Exception as exc:
            s["failed"] = True

            st.error(
                f"Could not start the turn "
                f"({type(exc).__name__}). Reset before trying again."
            )

            return

        st.rerun()
