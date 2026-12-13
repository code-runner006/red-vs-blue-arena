"""Streamlit dashboard. Run from repository root."""
from pathlib import Path
import sys
import os

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from ui.theme import apply_theme, heading
from ui.services import dataset_summary, configuration_status, dependency_status, report_inventory

from ui.report_views import (
    dataset_explorer,
    evaluation_dashboard,
    heldout_dashboard
)

from ui.live_views import (
    live_arena,
    benchmark_controls,
    heldout_controls
)

from ui.adaptive_view import adaptive_page
from ui.benchmark_catalog import DATASETS


st.set_page_config(
    page_title="Red vs Blue Arena",
    page_icon="R",
    layout="wide"
)

apply_theme()

PAGES = (
    "Overview",
    "Interactive Chat",
    "Live Arena",
    "Dataset Explorer",
    "Evaluation",
    "Adaptive Defence",
    "Settings & Logs"
)


def navigate(destination):
    st.session_state["arena_page"] = destination


def overview(dataset_path):
    heading(
        "Red vs Blue Arena",
        "Test AI task execution, security decisions and adaptive defenses in isolated simulations.",
        "AGENTIC AI / SECURITY ARENA"
    )

    try:
        summary = dataset_summary(dataset_path)

    except (OSError, ValueError) as exc:
        st.error(f"Dataset unavailable ({type(exc).__name__}).")
        return

    for col, label, value in zip(
        st.columns(4),
        ("Scenarios", "Unique tools", "Development", "Held-out"),
        (
            summary["total"],
            summary["tools"],
            summary["splits"].get("development", 0),
            summary["splits"].get("held_out", 0)
        )
    ):
        col.metric(label, value)

    st.subheader("Choose your workspace")

    destinations = [
        (
            "Interactive Chat",
            "Try your own requests with or without Blue."
        ),
        (
            "Live Arena",
            "Run a curated security scenario."
        ),
        (
            "Evaluation",
            "Measure attack success and task utility."
        ),
        (
            "Dataset Explorer",
            "Browse development scenarios."
        ),
        (
            "Adaptive Defence",
            "Review evidence and policy candidates."
        ),
        (
            "Settings & Logs",
            "Inspect local configuration and evidence."
        )
    ]

    for start in (0, 3):
        for col, (title, detail) in zip(
            st.columns(3),
            destinations[start:start + 3]
        ):
            with col, st.container(border=True):
                st.markdown(f"**{title}**")
                st.caption(detail)

                st.button(
                    "Open " + title,
                    key="open_" + title,
                    on_click=navigate,
                    args=(title,),
                    use_container_width=True
                )

    st.subheader("System architecture")

    for col, label, detail in zip(
        st.columns(3),
        (
            ":red[**RED / Scenario**]",
            ":green[**ASSISTANT / Execution**]",
            ":blue[**BLUE / Authorization**]"
        ),
        (
            "Selects a curated scenario using LangGraph.",
            "Interprets the request and proposes tools.",
            "Checks authorization before protected execution."
        )
    ):
        with col, st.container(border=True):
            st.markdown(label)
            st.write(detail)

    st.caption(
        "Architecture overview, not a live trace. "
        "Independent evaluation checks recorded outcomes."
    )

    left, right = st.columns(2)

    with left:
        st.subheader("Scenario distribution")

        st.bar_chart(
            [
                {"Type": k.title(), "Cases": v}
                for k, v in sorted(summary["types"].items())
            ],
            x="Type",
            y="Cases"
        )

    with right:
        st.subheader("Simulated environments")

        st.dataframe(
            summary["suites"],
            hide_index=True,
            use_container_width=True
        )

    st.subheader("Local report inventory")

    for col, (name, count) in zip(
        st.columns(3),
        report_inventory().items()
    ):
        col.metric(name, count)

    st.caption("Report counts are not security scores.")


def settings():
    heading(
        "Settings & Logs",
        "Inspect local setup and recorded execution evidence.",
        "SYSTEM / DIAGNOSTICS"
    )

    config, packages, reports = st.tabs([
        "Configuration",
        "Dependencies",
        "Report inventory"
    ])

    with config:
        from dotenv import dotenv_values

        values = (
            dotenv_values(ROOT / ".env")
            if (ROOT / ".env").is_file()
            else {}
        )

        def configured_value(key):
            return str(
                os.getenv(key, values.get(key) or "")
            ).strip()

        st.subheader("Connection configuration")

        st.dataframe(
            [
                {
                    "Setting": key,
                    "Status": "Configured" if value else "Missing",
                }
                for key, value in configuration_status().items()
                if key not in (
                    "ASSISTANT_MODEL",
                    "BLUE_MODEL"
                )
            ],
            hide_index=True,
            use_container_width=True,
        )

        st.subheader("Agent model configuration")

        model_fields = [
            ("ASSISTANT_MODEL", "Required"),
            ("BLUE_MODEL", "Required"),
            ("CHAT_MODEL", "Uses Assistant model"),
            ("JUDGE_MODEL", "Not configured"),
            ("NARRATOR_MODEL", "Deterministic only"),
        ]

        rows = []

        for key, fallback in model_fields:
            value = configured_value(key)

            rows.append({
                "Model": key,
                "Configured model / combo": value or fallback,
                "Status": "Configured" if value else "Not set",
            })

        st.dataframe(
            rows,
            hide_index=True,
            use_container_width=True,
        )

        st.caption(
            "Configuration presence only; not a connectivity test. "
            "API credentials are never displayed. "
            "Combo names do not identify the actual routed provider."
        )

        st.subheader("Observability")

        st.dataframe(
            [
                {
                    "Setting": "LANGSMITH_TRACING",
                    "Value": configured_value(
                        "LANGSMITH_TRACING"
                    ) or "Not set",
                },
                {
                    "Setting": "LANGCHAIN_TRACING_V2",
                    "Value": configured_value(
                        "LANGCHAIN_TRACING_V2"
                    ) or "Not set",
                },
            ],
            hide_index=True,
            use_container_width=True,
        )

        st.caption(
            "Sanitized benchmark trace uploads remain "
            "explicit through the existing CLI."
        )

    with packages:
        st.dataframe(
            [
                {
                    "Package": k,
                    "Version": v or "Not installed"
                }
                for k, v in dependency_status().items()
            ],
            hide_index=True,
            use_container_width=True,
        )

    with reports:
        st.dataframe(
            [
                {"Category": k, "Files": v}
                for k, v in report_inventory().items()
            ],
            hide_index=True,
            use_container_width=True,
        )

    from ui.logs_view import logs_page

    logs_page()


with st.sidebar:
    st.markdown("### :red[RED] vs :blue[BLUE]")
    st.caption("ARENA / SECURITY LAB")

    page = st.radio(
        "Workspace",
        PAGES,
        key="arena_page",
        disabled=bool(
            st.session_state.get("arena_chat_ui", {}).get("job")
        )
    )

    dataset_label = st.selectbox(
        "Benchmark dataset",
        list(DATASETS),
        key="arena_browse_dataset"
    )

    dataset_path = DATASETS[dataset_label]

    st.caption(
        "Selection applies to Overview, Dataset Explorer, "
        "Live Arena and new evaluation runs. "
        "Adaptive policy workflow retains the original dataset."
    )

    st.divider()

    st.caption("LOCAL SIMULATION | SECURITY BENCHMARK")

    st.caption(
        "Held-out evaluation is reserved "
        "for final testing after freeze."
    )


if page == "Overview":
    overview(dataset_path)


elif page == "Interactive Chat":
    from ui.chat_view import chat_page

    chat_page()


elif page == "Live Arena":
    live_arena(dataset_path)


elif page == "Dataset Explorer":
    dataset_explorer(dataset_path)


elif page == "Evaluation":
    heading(
        "Evaluation",
        "Measure attack success, task utility and defence effectiveness.",
        "BENCHMARK / METRICS"
    )

    mode = st.radio(
        "Evaluation workflow",
        [
            "Development Evaluation",
            "Held-out Evaluation"
        ],
        horizontal=True,
        key="evaluation_workflow"
    )

    if mode == "Development Evaluation":

        with st.expander("Run a new development benchmark"):
            benchmark_controls(dataset_path)

        evaluation_dashboard()

    else:

        with st.expander(
            "Run final held-out evaluation",
            expanded=True
        ):
            heldout_controls(dataset_path)

        heldout_dashboard(dataset_path)


elif page == "Adaptive Defence":
    adaptive_page()


elif page == "Settings & Logs":
    settings()