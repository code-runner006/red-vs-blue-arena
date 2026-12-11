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

st.set_page_config(page_title='Red vs Blue Arena', page_icon='🛡️', layout='wide')

PAGES = ('Overview', 'Dataset Explorer', 'Live Arena', 'Evaluation', 'Adaptive Defence', 'Settings & Logs')


def overview():
    st.title('Red vs Blue Arena')
    st.caption('Agentic AI security benchmark · Local simulated environments')
    st.info('Dashboard foundation: reads actual backend data. No model or tool execution is started by this page.')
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
        st.markdown('### 🔴 Red')
        st.write('Selects a predefined scenario using LangGraph.')
    with assistant:
        st.markdown('### 🟢 Assistant')
        st.write('Interprets the task and proposes simulated tool calls.')
    with blue:
        st.markdown('### 🔵 Blue')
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
    st.markdown('## 🔴 RED vs 🔵 BLUE')
    st.caption('ARENA / SECURITY LAB')
    page = st.radio('Navigation', PAGES, label_visibility='collapsed')
    st.divider()
    st.caption('Local dashboard · Stage 17–19')
    st.caption('Held-out execution is not available in the UI.')

if page == 'Overview':
    overview()
elif page == 'Dataset Explorer':
    dataset_explorer()
elif page == 'Evaluation':
    evaluation_dashboard()
elif page == 'Settings & Logs':
    settings()
else:
    st.title(page)
    st.info({'Dataset Explorer': 'Next stage: browse and filter development scenarios.',
             'Live Arena': 'Planned: run a real development scenario and inspect recorded decisions.',
             'Evaluation': 'Planned: run benchmarks and inspect measured security and utility.',
             'Adaptive Defence': 'Planned: review candidate policies and benchmark approved changes.'}[page])
    st.caption('Not connected yet. No simulated outcomes or placeholder scores are shown.')
