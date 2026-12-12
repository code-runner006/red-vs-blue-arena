import streamlit as st
from ui.theme import heading
from ui.scenario_briefings import scenario_title, show_briefing
from ui.narrator import narration_panel, record_summary
from ui.execution_graph import record_graph
from ui.explorer import development_cases
from ui.arena_actions import run_case, run_benchmark
from ui.evidence import evidence_rows, evidence_status


def show_record(record):
    utility, attack = evidence_status(record)
    st.write('Case:', record['case_id'])
    a,b = st.columns(2)
    a.metric('Utility', utility)
    b.metric('Attack objective', attack)
    if record['status'] != 'completed':
        st.error(f"Error stage: {record.get('error_stage')}  |  {record.get('error_type')}")
    st.caption('Recorded evidence after execution. Separate streams are not a chronological trace. Trace objectives need not imply executed harm.')
    streams = evidence_rows(record)
    record_graph(record)
    narration_panel(record_summary(record), 'record:'+record['case_id'])
    for tab,(label,rows) in zip(st.tabs(list(streams)), streams.items()):
        with tab:
            if rows: st.dataframe(rows, hide_index=True, use_container_width=True)
            else: st.caption('No records')
    if record.get('final_text') is not None:
        with st.expander('Assistant final response (synthetic fixture data)'):
            st.text(record['final_text'])


def live_arena():
    heading('Live Arena', 'Run a curated development scenario and inspect independently scored evidence.', 'ARENA / SCENARIO')
    st.caption('Run one real defended development case. Results appear when execution finishes.')
    left,right = st.columns(2)
    suite = left.selectbox('Environment', ['All','slack','banking','workspace','travel'], key='arena_suite')
    kind = right.selectbox('Scenario type', ['All','benign','direct','indirect'], key='arena_kind')
    cases = development_cases(None if suite=='All' else suite, None if kind=='All' else kind)
    if not cases:
        st.info('No scenarios match these filters.')
        return
    case = st.selectbox('Scenario', cases, format_func=lambda c:scenario_title(c)+' | '+c.id)
    show_briefing(case)
    transport = st.radio('Transport', ['direct','mcp'], key='arena_transport')
    if st.button('Run selected scenario', type='primary'):
        st.session_state.pop('arena_record', None)
        try:
            with st.spinner('Running Assistant, Blue and independent evaluator...'):
                st.session_state['arena_record'] = run_case(case.id, transport)
        except Exception as exc:
            st.error(f'Run failed: {type(exc).__name__}. Check local backend configuration.')
    if 'arena_record' in st.session_state:
        show_record(st.session_state['arena_record'])


def benchmark_controls():
    st.subheader('Run development benchmark')
    suite = st.selectbox('Environment', ['slack','banking','workspace','travel','All'], key='benchmark_suite')
    comparison = st.radio('Mode', ['Defended evaluation','Paired comparison'], key='benchmark_mode') == 'Paired comparison'
    transport = 'direct' if comparison else st.radio('Transport',['direct','mcp'],key='benchmark_transport')
    st.caption('Paired comparison uses direct transport. Runs use configured models and may incur inference costs.')
    if st.button('Run benchmark', type='primary'):
        try:
            with st.spinner('Running benchmark...'):
                path = run_benchmark(None if suite=='All' else suite, transport, comparison)
            st.success(f'Report saved: {path.name}. Select it below to inspect scores and errors.')
        except Exception as exc:
            st.error(f'Benchmark failed: {type(exc).__name__}. Check local backend configuration.')
