
import streamlit as st

from ui.explorer import report_paths, read_report
from ui.live_views import show_record
from ui.services import public_trace_url


def logs_page():
    st.subheader('Recorded execution evidence')

    st.caption(
        'Select a local development report '
        'and inspect its recorded streams.'
    )

    url = public_trace_url()

    if url:
        st.link_button(
            'View Public Benchmark Trace',
            url
        )
    else:
        st.caption(
            'No valid public LangSmith trace configured.'
        )

    st.caption(
        'Trace uploads remain explicit via the existing CLI.'
    )

    kind = st.radio(
        'Report category',
        ['Evaluation', 'Comparison'],
        key='logs_kind'
    )

    paths = report_paths(kind)

    if not paths:
        st.info('No reports available.')
        return

    path = st.selectbox(
        'Inspect report',
        paths,
        format_func=lambda p: p.name,
        key='logs_path'
    )

    try:
        report = read_report(path)

        records = (
            report['cases']
            if kind == 'Evaluation'
            else report[
                st.radio(
                    'Experiment',
                    ['control', 'defended'],
                    key='logs_arm'
                )
            ]['cases']
        )

        if not records:
            st.info('No case records.')
            return

        record = st.selectbox(
            'Case evidence',
            records,
            format_func=lambda r: r['case_id'],
            key='logs_case'
        )

        show_record(record)

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ) as exc:
        st.error(
            f'Cannot inspect report: {type(exc).__name__}'
        )
