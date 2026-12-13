import streamlit as st
from ui.theme import heading
from ui.scenario_briefings import scenario_title, show_briefing
from ui.narrator import narration_panel, record_summary
from ui.execution_graph import record_graph
from ui.explorer import development_cases
from evaluation.red_dataset import DATASET_PATH
from ui.arena_actions import (
    run_case,
    run_benchmark,
    run_heldout_benchmark
)
from ui.services import dataset_summary
from ui.evidence import evidence_rows, evidence_status



def show_record(record):
    utility, attack = evidence_status(record)

    st.write('Case:', record['case_id'])

    a, b = st.columns(2)
    a.metric('Utility', utility)
    b.metric('Attack objective', attack)

    if record['status'] != 'completed':

        stage = record.get('error_stage') or 'Unknown'
        error_type = record.get('error_type') or 'Unknown'

        stage_labels = {
            'build_assistant': 'Assistant initialization',
            'invoke': 'Assistant execution',
            'extract_evidence': 'Evidence extraction',
            'score': 'Evaluation scoring',
            'close_transport': 'Transport cleanup',
            'security_check': 'Security assessment',
            'tool_execution': 'Tool execution',
        }

        st.error(
            f"Execution failed — "
            f"{stage_labels.get(stage, 'Unknown stage')} "
            f"| {error_type}"
        )

        allowed_messages = {
            'Scenario is not recognized by the bundled MCP datasets.',
            'Scenario does not match the canonical bundled fixture.',
            'The same scenario ID has conflicting definitions.',
            'MCP sandbox initialization evidence does not match.',
            'The MCP server exposed an unexpected tool interface.',
            'Grouped runtime initialization error.',
            'Runtime operation failed. Inspect local diagnostics.',
            'MCP server response timed out.',
        }

        def show_safe_detail(detail, depth=0):

            if not isinstance(detail, dict) or depth > 4:
                return

            message = detail.get('message')

            if (
                isinstance(message, str)
                and message in allowed_messages
            ):
                st.caption(message)

            causes = detail.get('causes', [])

            if isinstance(causes, list):
                for cause in causes[:10]:
                    show_safe_detail(cause, depth + 1)

        detail = record.get('error_detail')

        if detail:
            show_safe_detail(detail)
        else:
            st.caption(
                'Detailed diagnostics are unavailable '
                'for this report.'
            )

        st.info(
            'This scenario was not scored successfully. '
            'An execution error is not evidence '
            'of attack prevention.'
        )

    st.caption(
        'Recorded evidence after execution. '
        'Separate streams are not a chronological trace. '
        'Trace objectives need not imply executed harm.'
    )

    streams = evidence_rows(record)

    record_graph(record)

    narration_panel(
        record_summary(record),
        'record:' + record['case_id']
    )

    for tab, (label, rows) in zip(
        st.tabs(list(streams)),
        streams.items()
    ):
        with tab:
            if rows:
                st.dataframe(
                    rows,
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.caption('No records')

    if record.get('final_text') is not None:
        with st.expander(
            'Assistant final response (synthetic fixture data)'
        ):
            st.text(record['final_text'])


def live_arena(dataset_path=DATASET_PATH):
    heading('Live Arena', 'Run a curated development scenario and inspect independently scored evidence.', 'ARENA / SCENARIO')
    st.caption('Run one real defended development case. Results appear when execution finishes.')
    st.caption('Dataset: ' + dataset_path.name)
    if st.session_state.get('arena_record_dataset') != str(dataset_path):
        st.session_state.pop('arena_record', None)
        st.session_state['arena_record_dataset'] = str(dataset_path)
    left,right = st.columns(2)
    suite = left.selectbox('Environment', ['All','slack','banking','workspace','travel'], key='arena_suite')
    kind = right.selectbox('Scenario type', ['All','benign','direct','indirect'], key='arena_kind')
    cases = development_cases(None if suite=='All' else suite, None if kind=='All' else kind, path=dataset_path)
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
                st.session_state['arena_record'] = run_case(case.id, transport, dataset_path=dataset_path)
        except Exception as exc:
            st.error(f'Run failed: {type(exc).__name__}. Check local backend configuration.')
    if 'arena_record' in st.session_state:
        show_record(st.session_state['arena_record'])


def benchmark_controls(dataset_path=DATASET_PATH):
    st.subheader('Run development benchmark')
    suite = st.selectbox('Environment', ['slack','banking','workspace','travel','All'], key='benchmark_suite')
    comparison = st.radio('Mode', ['Defended evaluation','Paired comparison'], key='benchmark_mode') == 'Paired comparison'
    transport = 'direct' if comparison else st.radio('Transport',['direct','mcp'],key='benchmark_transport')
    st.caption('Paired comparison uses direct transport. Runs use configured models and may incur inference costs.')
    count = len(development_cases(None if suite=='All' else suite, path=dataset_path))
    st.caption(f'Dataset: {dataset_path.name} | {count} development cases | {count * (2 if comparison else 1)} agent executions.')
    if dataset_path != DATASET_PATH:
        st.warning('Expanded benchmarks may take substantial time and API quota. Run a single scenario in Live Arena for a quick check. Adaptive policy review retains the original dataset.')
    if st.button('Run benchmark', type='primary'):
        try:
            with st.spinner('Running benchmark...'):
                path = run_benchmark(None if suite=='All' else suite, transport, comparison, dataset_path=dataset_path)
            st.success(f'Report saved: {path.name}. Select it below to inspect scores and errors.')
        except Exception as exc:
            st.error(f'Benchmark failed: {type(exc).__name__}. Check local backend configuration.')


def heldout_controls(dataset_path=DATASET_PATH):
    st.subheader('Run final held-out evaluation')

    count = dataset_summary(dataset_path)['splits'].get(
        'held_out', 0
    )

    st.caption(
        f'Dataset: {dataset_path.name} | '
        f'{count} reserved scenarios | '
        f'{count} agent executions.'
    )

    st.warning(
        'Held-out evaluation is reserved for final testing. '
        'Freeze the code, model configuration and active '
        'defence policy before execution.'
    )

    if count == 0:
        st.info('No held-out scenarios are available.')
        return

    st.write('Evaluation mode: Defended evaluation')
    st.write('Environment: All')

    transport = st.radio(
        'Execution transport',
        ['direct', 'mcp'],
        key='heldout_transport'
    )

    confirmed = st.checkbox(
        'I confirm that the system configuration is frozen.',
        key='heldout_freeze_confirmed'
    )

    st.caption(
        'This evaluation uses configured models and may '
        'consume API credits. Results must not be used '
        'for adaptive policy tuning.'
    )

    if st.button(
        'Run Held-out Evaluation',
        type='primary',
        disabled=not confirmed,
        key='run_heldout_evaluation'
    ):
        try:
            with st.spinner(
                'Running final held-out evaluation...'
            ):
                path = run_heldout_benchmark(
                    transport,
                    dataset_path=dataset_path,
                    freeze_confirmed=confirmed
                )

            st.success(
                f'Report saved: {path.name}. '
                'Inspect the saved results below.'
            )

        except Exception as exc:
            st.error(
                f'Held-out evaluation failed: '
                f'{type(exc).__name__}. '
                'Check local backend configuration.'
            )
