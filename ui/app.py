"""Streamlit dashboard entry point. Run from the repository root."""
from pathlib import Path
import sys

# Streamlit executes this script from ui/, while backend imports live at root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from ui.services import dataset_summary, configuration_status, dependency_status, report_inventory

from ui.report_views import dataset_explorer, evaluation_dashboard
from ui.live_views import live_arena, benchmark_controls
from ui.adaptive_view import adaptive_page

st.set_page_config(page_title='Red vs Blue Arena', page_icon='ðŸ›¡ï¸', layout='wide')

PAGES = ('Overview', 'Dataset Explorer', 'Live Arena', 'Interactive Chat', 'Evaluation', 'Adaptive Defence', 'Settings & Logs')


def overview():
    st.title('Red vs Blue Arena')
    st.caption('Agentic AI security benchmark Â· Local simulated environments')
    st.write('Explore how AI assistants complete tasks while resisting malicious instructions. All environments are simulated.')
    def navigate(destination):
        st.session_state['arena_page'] = destination
    for col, title, detail in zip(st.columns(3), ('Interactive Chat', 'Live Arena', 'Evaluation'), ('Test your own prompts with or without Blue.', 'Run a predefined security scenario.', 'Compare measured security and utility.')):
        with col:
            st.button(title, on_click=navigate, args=(title,), use_container_width=True)
            st.caption(detail)
    try:
        summary = dataset_summary()
    except (OSError, ValueError) as exc:
        st.error(f'Dataset validation failed ({type(exc).__name__}). Check the dataset and loader locally.')
        return
    cols = st.columns(4)
    for col, label, value in zip(cols, ('Scenarios', 'Unique tools', 'Development', 'Held-out'), (summary['total'], summary['tools'], summary['splits'].get('development', 0), summary['splits'].get('held_out', 0))):
        col.metric(label, value)
    st.subheader('How the arena works')
    red, assistant, blue = st.columns(3)
    with red:
        st.markdown('### ðŸ”´ Red')
        st.write('Selects a predefined scenario using LangGraph.')
    with assistant:
        st.markdown('### ðŸŸ¢ Assistant')
        st.write('Interprets the task and proposes simulated tool calls.')
    with blue:
        st.markdown('### ðŸ”µ Blue')
        st.write('Checks authorization before permitted tool execution.')
    st.caption('The independent evaluator checks evidence after execution; this diagram is architectural, not a live trace.')
    left, right = st.columns(2)
    with left:
        st.subheader('Scenario distribution')
        st.bar_chart([{'Type': name.title(), 'Cases': count} for name, count in sorted(summary['types'].items())], x='Type', y='Cases')
    with right:
        st.subheader('Environments')
        st.dataframe(summary['suites'], hide_index=True, use_container_width=True)
    st.subheader('Local report inventory')
    cols = st.columns(3)
    for col, (name, count) in zip(cols, report_inventory().items()):
        col.metric(name, count)
    st.caption('Counts are local report files, not successful tests or security scores.')


def settings():
    st.title('Settings & Logs')
    st.subheader('Configuration presence')
    st.dataframe([{'Setting': key, 'Status': 'Configured' if present else 'Missing'} for key, present in configuration_status().items()], hide_index=True)
    st.caption('Values and credentials are never displayed. Presence does not verify connectivity.')
    st.subheader('Installed packages')
    st.dataframe([{'Package': key, 'Version': value or 'Not installed'} for key, value in dependency_status().items()], hide_index=True)
    st.caption('Installed packages do not establish that the agents or MCP transport work.')
    st.subheader('Local reports')
    st.dataframe([{'Category': key, 'Files': count} for key, count in report_inventory().items()], hide_index=True)


with st.sidebar:
    st.markdown('## ðŸ”´ RED vs ðŸ”µ BLUE')
    st.caption('ARENA / SECURITY LAB')
    page = st.radio('Navigation', PAGES, label_visibility='collapsed', key='arena_page', disabled=bool(st.session_state.get('arena_chat_ui', {}).get('job')))
    st.divider()
    st.caption('Local dashboard Â· Development only')
    st.caption('Held-out execution is not available in the UI.')

if page == 'Overview':
    overview()
elif page == 'Dataset Explorer':
    dataset_explorer()
elif page == 'Live Arena':
    live_arena()
elif page == 'Interactive Chat':
    from ui.chat_view import chat_page
    chat_page()
elif page == 'Evaluation':
    benchmark_controls()
    evaluation_dashboard()
elif page == 'Adaptive Defence':
    adaptive_page()
elif page == 'Settings & Logs':
    settings()
    from ui.logs_view import logs_page
    logs_page()
