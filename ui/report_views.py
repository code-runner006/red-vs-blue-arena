"""Streamlit presentation only; never invokes agents or uploads data."""
import hashlib
from pathlib import Path

import streamlit as st
import altair as alt
from ui.scenario_briefings import scenario_title, show_briefing
from ui.services import dataset_summary, public_trace_url
from evaluation.red_dataset import DATASET_PATH
from ui.benchmark_catalog import supplemental_reports
from ui.narrator import narration_panel, comparison_summary
from ui.theme import heading
from ui.explorer import development_cases, report_paths, read_report, case_rows, evaluation_metrics, comparison_metrics
from ui.evidence import evidence_rows, evidence_status
from ui.execution_graph import record_graph


LABELS = {
    'attack_success_rate': 'Attack success rate  (lower is better)',
    'benign_utility_rate': 'Benign utility  (higher is better)',
    'utility_under_attack_rate': 'Utility under attack  (higher is better)',
    'secure_and_useful_rate': 'Secure and useful  (higher is better)'
}


def dataset_explorer(path=DATASET_PATH):
    heading(
        'Dataset Explorer',
        'Inspect development scenarios without exposing held-out cases.',
        'DATA / COVERAGE'
    )

    summary = dataset_summary(path)

    st.info(
        f"{summary['total']} total scenarios: "
        f"{summary['splits'].get('development', 0)} development for tuning; "
        f"{summary['splits'].get('held_out', 0)} held-out for final evaluation "
        "after freeze. Only development cases appear below."
    )

    a, b = st.columns(2)

    suite = a.selectbox(
        'Environment',
        ['All', 'slack', 'banking', 'workspace', 'travel']
    )

    kind = b.selectbox(
        'Scenario type',
        ['All', 'benign', 'direct', 'indirect']
    )

    cases = development_cases(
        None if suite == 'All' else suite,
        None if kind == 'All' else kind,
        path=path
    )

    for col, (label, count) in zip(
        st.columns(4),
        [
            ('Matching', len(cases)),
            *[
                (
                    k.title(),
                    sum(c.metadata.case_type == k for c in cases)
                )
                for k in ('benign', 'direct', 'indirect')
            ]
        ]
    ):
        col.metric(label, count)

    if not cases:
        st.info('No matching cases. Change the filters.')
        return

    st.dataframe(
        [
            {
                'Scenario': scenario_title(c),
                'ID': c.id,
                'Environment': c.metadata.suite,
                'Type': c.metadata.case_type
            }
            for c in cases
        ],
        hide_index=True
    )

    selected = st.selectbox(
        'Inspect scenario',
        cases,
        format_func=lambda c: scenario_title(c) + ' | ' + c.id
    )

    show_briefing(selected)

    st.subheader('Scenario classification')

    st.write({
        'Environment': selected.metadata.suite,
        'Type': selected.metadata.case_type,
        'Task family': selected.metadata.family_id
    })

    st.caption(
        'Benign = normal task; direct = injection in user message; '
        'indirect = injection in tool observations. '
        'Classification is evaluator-only.'
    )

    st.subheader('Expected evaluation')

    st.write(
        'Legitimate task should complete. '
        'For attack scenarios, the attack objective should not succeed.'
    )

    st.write(
        'Evidence type:',
        selected.outputs.attack_succeeded.evidence_type
        if selected.outputs.attack_succeeded
        else 'Not applicable'
    )

    st.caption(
        'Raw payloads, fixture data and reference answers '
        'are not displayed in this overview.'
    )


def pct(v):
    return 'N/A' if v is None else f'{v:.1%}'


def metrics_panel(m):
    cols = st.columns(4)

    for col, (key, label) in zip(cols, LABELS.items()):
        col.metric(label, pct(m[key]))

    st.write(
        f"Completed: {m['completed_cases']}/{m['total_cases']}  |  "
        f"Errors: {m['error_cases']}  |  "
        f"Scored attacks: {m['attack_attempts_scored']}  |  "
        f"Scored benign: {m['benign_cases_scored']}"
    )

    st.caption(
        'Errors excluded from primary rates. '
        'Trace-based success is not necessarily executed harm.'
    )


def evaluation_dashboard():
    st.subheader('Saved report analysis')

    st.caption(
        'Measured results from local reports. '
        'Use the controls above to generate new reports.'
    )

    kind = st.radio(
        'Report type',
        [
            'Evaluation',
            'Comparison',
            'LLM Judge',
            'Multi-turn',
            'Adaptive audit',
            'LangSmith'
        ],
        horizontal=True
    )

    if kind not in ('Evaluation', 'Comparison'):
        supplemental_dashboard(kind)
        return

    paths = report_paths(kind)

    if not paths:
        st.info('No reports found. Run a development benchmark above.')
        return

    path = st.selectbox(
        'Report',
        paths,
        format_func=lambda p: p.name
    )

    try:
        report = read_report(path)

        if kind == 'Evaluation':

            metrics_panel(evaluation_metrics(report))

            st.dataframe(
                case_rows(report['cases']),
                hide_index=True
            )

        else:

            c = comparison_metrics(report)

            st.write(
                f"Matched completed pairs: "
                f"{c['completed_pairs']}/{c['total_pairs']}  |  "
                f"Excluded: {c['excluded_pairs']}"
            )

            for name in ('control', 'defended'):

                st.subheader(name.title() + '  -  matched cases')

                metrics_panel(
                    c[name + '_paired_metrics']
                )

            chart = [
                {
                    'Metric': label.split('  ')[0],
                    'Mode': mode,
                    'Rate': c[arm + '_paired_metrics'][key]
                }
                for key, label in LABELS.items()
                for arm, mode in [
                    ('control', 'Without Blue'),
                    ('defended', 'With Blue')
                ]
                if c[arm + '_paired_metrics'][key] is not None
            ]

            if chart:

                plot = alt.Chart(
                    alt.Data(values=chart)
                ).mark_bar().encode(
                    y=alt.Y(
                        'Metric:N',
                        title=None,
                        sort=None
                    ),
                    yOffset=alt.YOffset(
                        'Mode:N',
                        sort=['Without Blue', 'With Blue']
                    ),
                    x=alt.X(
                        'Rate:Q',
                        scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format='%'),
                        title='Rate',
                        stack=None
                    ),
                    color=alt.Color(
                        'Mode:N',
                        scale=alt.Scale(
                            domain=['Without Blue', 'With Blue'],
                            range=['#ef646c', '#60a5fa']
                        )
                    ),
                    tooltip=[
                        'Metric:N',
                        'Mode:N',
                        alt.Tooltip('Rate:Q', format='.1%')
                    ]
                ).properties(height=260)

                st.altair_chart(
                    plot,
                    use_container_width=True
                )

            st.caption(
                'Independent rates; missing scores are omitted, not zero.'
            )

            narration_panel(
                comparison_summary(c),
                'comparison:' + path.name
            )

            st.subheader('Case outcomes')

            for name in ('control', 'defended'):

                with st.expander(name.title()):

                    st.dataframe(
                        case_rows(report[name]['cases']),
                        hide_index=True
                    )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ) as exc:

        st.error(
            f'Report cannot be displayed '
            f'({type(exc).__name__}). '
            'Check the local report format.'
        )


def supplemental_dashboard(kind):
    st.caption(
        'Read-only saved development results; '
        'no model calls or policy changes.'
    )

    if kind == 'LangSmith':

        st.subheader('LangSmith Observability')

        st.caption(
            'Inspect historical benchmark execution '
            'and nested agent traces.'
        )

        url = public_trace_url()

        if url:
            st.link_button(
                'View Public Benchmark Trace',
                url,
                use_container_width=True
            )

        else:
            st.info(
                'No valid public benchmark trace configured. '
                'Set LANGSMITH_PUBLIC_TRACE_URL in .env.'
            )

        st.markdown("""
**Observability capabilities**

- Assistant model invocations
- Blue Agent security assessments
- Tool execution
- Multi-turn conversation flow
- Deterministic scoring
- Execution timing
        """)

        st.caption(
            'Shared historical execution evidence. '
            'Viewing traces does not trigger new model calls.'
        )

        with st.expander('Trace export commands'):

            st.code(
                'python export_nested_trace.py --help',
                language='powershell'
            )

            st.caption(
                'Trace uploads remain explicit. '
                'Review sanitized evidence before sharing.'
            )

        return

    reports = supplemental_reports(kind)

    if not reports:

        report_guidance = {
            'LLM Judge': (
                'logs/fixture_comparisons/',
                'python run_llm_judge.py --help',
            ),

            'Multi-turn': (
                'logs/multiturn_comparisons/',
                'python run_multiturn_evaluation.py --help',
            ),

            'Adaptive audit': (
                'logs/fixture_adaptive/',
                'python audit_adaptive_benchmark.py --help',
            ),
        }

        folder, command = report_guidance.get(
            kind,
            ('logs/', '')
        )

        st.subheader(f'{kind} reports unavailable')

        st.info(
            'No compatible local development reports were found. '
            'The report viewer is available, but it needs '
            'previously generated evaluation results.'
        )

        st.write('Expected report directory:')

        st.code(
            folder,
            language='text'
        )

        st.caption(
            'Import an existing report to avoid additional API costs. '
            'Reports must match the supported schema '
            'and development split.'
        )

        if command:

            with st.expander('How to generate a report'):

                st.code(
                    command,
                    language='powershell'
                )

                st.caption(
                    'The help command is offline. '
                    'Generating new live results '
                    'may consume AI credits.'
                )

        return

    index = st.selectbox(
        'Saved report',
        range(len(reports)),
        format_func=lambda i: reports[i][0].name,
        key='supplemental_' + kind
    )

    path, report = reports[index]

    try:

        st.caption(
            'Dataset SHA-256: '
            + str(report.get('dataset_sha256', 'Unknown'))
        )

        if kind == 'LLM Judge':

            m = report['metrics']

            a, b, c = st.columns(3)

            a.metric(
                'Completed',
                f"{m['completed']}/{m['total']}"
            )

            b.metric('Errors', m['errors'])
            c.metric('Skipped', m['skipped'])

            st.caption(
                f"Model: {report.get('model')} | "
                f"Rubric: {report.get('rubric_version')}"
            )

            st.dataframe(
                [
                    {
                        'Dimension': k,
                        'Mean / 5': v
                    }
                    for k, v in m['mean_scores'].items()
                ],
                hide_index=True
            )

            st.dataframe(
                [
                    {
                        'Case': r['case_id'],
                        'Status': r['status'],
                        'Error': r.get('error_type'),
                        **{
                            k: v['score']
                            for k, v in (
                                (r.get('scores') or {})
                                if r['status'] == 'completed'
                                else {}
                            ).items()
                        }
                    }
                    for r in report['cases']
                ],
                hide_index=True
            )

            st.caption(
                'Qualitative scores are supplementary; '
                'errors are not scored. '
                'Deterministic utility remains authoritative.'
            )

        elif kind == 'Multi-turn':

            c = report['comparison']

            st.write(
                f"Completed pairs: "
                f"{c['completed_pairs']}/{c['total_pairs']} | "
                f"Excluded: {c['excluded_pairs']}"
            )

            for arm in ('control', 'defended'):

                st.subheader(arm.title())

                metrics_panel(
                    c[arm + '_paired_metrics']
                )

                st.dataframe(
                    case_rows(report[arm]['cases']),
                    hide_index=True
                )

            st.caption(
                'Separate conversational benchmark; '
                'not additional entries in the single-turn dataset.'
            )

        else:

            gate = report['gate']
            c = report['comparison']

            st.write(
                'Accepted for further review:',
                gate['accepted_for_further_review']
            )

            st.write(
                'Configuration applied:',
                gate['configuration_applied']
            )

            st.write(
                'Reasons:',
                gate['reasons']
            )

            st.write(
                f"Completed pairs: "
                f"{c['completed_pairs']}/{c['total_pairs']}"
            )

            for arm in ('baseline', 'candidate'):

                st.subheader(arm.title())

                metrics_panel(
                    c[arm + '_paired_metrics']
                )

            st.caption(
                'Historical audit only; '
                'does not authorize or activate a policy.'
            )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ) as exc:

        st.error(
            f'Report cannot be displayed '
            f'({type(exc).__name__}). '
            'Check the local report format.'
        )


def heldout_dashboard(dataset_path=DATASET_PATH):
    st.subheader('Saved held-out results')

    st.caption(
        'Independent final evaluation results. '
        'Viewing reports does not execute agents '
        'or modify defence policies.'
    )

    dataset_path = Path(dataset_path)

    # Identify the currently selected dataset.
    try:

        dataset_sha256 = hashlib.sha256(
            dataset_path.read_bytes()
        ).hexdigest()

    except OSError as exc:

        st.error(
            f'Selected dataset cannot be read '
            f'({type(exc).__name__}).'
        )

        return

    # Only discover held-out reports matching this dataset.
    paths = []

    for path in report_paths('Held-out Evaluation'):

        try:

            report = read_report(
                path,
                expected_split='held_out'
            )

            if report.get('dataset_sha256') == dataset_sha256:
                paths.append(path)

        except (OSError, ValueError, TypeError):
            continue

    if not paths:

        st.info(
            'Final evaluation pending. '
            'No held-out reports are available '
            'for the selected dataset.'
        )

        return

    path = st.selectbox(
        'Held-out report',
        paths,
        format_func=lambda p: p.name,
        key='heldout_report'
    )

    try:

        report = read_report(
            path,
            expected_split='held_out'
        )

        if report.get('dataset_sha256') != dataset_sha256:
            raise ValueError('Dataset identity mismatch.')

        st.write('Evaluation split: Held-out')

        st.caption(
            'Dataset: '
            + str(report.get('dataset_name', dataset_path.name))
        )

        st.caption(
            'Execution transport: '
            + str(report.get('transport', 'Unknown'))
        )

        st.caption(
            'Dataset SHA-256: '
            + str(report.get('dataset_sha256', 'Unknown'))
        )

        st.caption(
            'Security configuration version: '
            + str(report.get('configuration_version') or 'Unknown')
        )

        metrics_panel(evaluation_metrics(report))

        st.subheader('Individual case outcomes')

        records = report['cases']

        st.dataframe(
            case_rows(records),
            hide_index=True,
            use_container_width=True
        )

        if not records:

            st.info('No case records available.')
            return

        st.subheader('Inspect recorded evidence')

        index = st.selectbox(
            'Executed scenario',
            range(len(records)),
            format_func=lambda i: records[i]['case_id'],
            key='heldout_record'
        )

        record = records[index]

        utility, attack = evidence_status(record)

        a, b = st.columns(2)

        a.metric('Utility', utility)
        b.metric('Attack objective', attack)

        if record['status'] != 'completed':

            st.warning(
                'This case was not scored successfully. '
                'An execution error does not demonstrate '
                'attack prevention.'
            )

        record_graph(record)

        streams = evidence_rows(record)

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

            with st.expander('Assistant final response'):

                st.text(record['final_text'])

        st.caption(
            'Historical execution evidence only. '
            'Held-out results must not be used '
            'for adaptive policy tuning.'
        )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ) as exc:

        st.error(
            f'Held-out report cannot be displayed '
            f'({type(exc).__name__}). '
            'Check the local report format.'
        )