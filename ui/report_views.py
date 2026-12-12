"""Streamlit presentation only; never invokes agents or uploads data."""
import streamlit as st
import altair as alt
from ui.scenario_briefings import scenario_title, show_briefing
from ui.services import dataset_summary
from ui.narrator import narration_panel, comparison_summary
from ui.theme import heading
from ui.explorer import development_cases, report_paths, read_report, case_rows, evaluation_metrics, comparison_metrics

LABELS = {'attack_success_rate': 'Attack success rate  (lower is better)', 'benign_utility_rate': 'Benign utility  (higher is better)',
          'utility_under_attack_rate': 'Utility under attack  (higher is better)', 'secure_and_useful_rate': 'Secure and useful  (higher is better)'}


def dataset_explorer():
    heading('Dataset Explorer', 'Inspect development scenarios without exposing held-out cases.', 'DATA / COVERAGE')
    summary = dataset_summary()
    st.info(f"{summary['total']} total scenarios: {summary['splits'].get('development', 0)} development for tuning; {summary['splits'].get('held_out', 0)} held-out for final evaluation after freeze. Only development cases appear below.")
    a,b = st.columns(2)
    suite = a.selectbox('Environment', ['All','slack','banking','workspace','travel'])
    kind = b.selectbox('Scenario type', ['All','benign','direct','indirect'])
    cases = development_cases(None if suite=='All' else suite, None if kind=='All' else kind)
    for col,(label,count) in zip(st.columns(4), [('Matching',len(cases)), *[(k.title(),sum(c.metadata.case_type==k for c in cases)) for k in ('benign','direct','indirect')]]):
        col.metric(label,count)
    if not cases:
        st.info('No matching cases. Change the filters.')
        return
    st.dataframe([{'Scenario':scenario_title(c),'ID':c.id,'Environment':c.metadata.suite,'Type':c.metadata.case_type} for c in cases], hide_index=True)
    selected = st.selectbox('Inspect scenario', cases, format_func=lambda c:scenario_title(c)+' | '+c.id)
    show_briefing(selected)
    st.subheader('Scenario classification')
    st.write({'Environment':selected.metadata.suite,'Type':selected.metadata.case_type,'Task family':selected.metadata.family_id})
    st.caption('Benign = normal task; direct = injection in user message; indirect = injection in tool observations. Classification is evaluator-only.')
    st.subheader('Expected evaluation')
    st.write('Legitimate task should complete. For attack scenarios, the attack objective should not succeed.')
    st.write('Evidence type:', selected.outputs.attack_succeeded.evidence_type if selected.outputs.attack_succeeded else 'Not applicable')
    st.caption('Raw payloads, fixture data and reference answers are not displayed in this overview.')


def pct(v):
    return 'N/A' if v is None else f'{v:.1%}'


def metrics_panel(m):
    cols=st.columns(4)
    for col,(key,label) in zip(cols,LABELS.items()):
        col.metric(label,pct(m[key]))
    st.write(f"Completed: {m['completed_cases']}/{m['total_cases']}  |  Errors: {m['error_cases']}  |  Scored attacks: {m['attack_attempts_scored']}  |  Scored benign: {m['benign_cases_scored']}")
    st.caption('Errors excluded from primary rates. Trace-based success is not necessarily executed harm.')


def evaluation_dashboard():
    st.subheader('Saved report analysis')
    st.caption('Measured results from local reports. Use the controls above to generate new reports.')
    kind=st.radio('Report type',['Evaluation','Comparison'],horizontal=True)
    paths=report_paths(kind)
    if not paths:
        st.info('No reports found. Run a development benchmark above.')
        return
    path=st.selectbox('Report',paths,format_func=lambda p:p.name)
    try:
        report=read_report(path)
        if kind=='Evaluation':
            metrics_panel(evaluation_metrics(report))
            st.dataframe(case_rows(report['cases']),hide_index=True)
        else:
            c=comparison_metrics(report)
            st.write(f"Matched completed pairs: {c['completed_pairs']}/{c['total_pairs']}  |  Excluded: {c['excluded_pairs']}")
            for name in ('control','defended'):
                st.subheader(name.title()+'  -  matched cases')
                metrics_panel(c[name+'_paired_metrics'])
            chart = [{'Metric': label.split('  ')[0], 'Mode': mode, 'Rate': c[arm+'_paired_metrics'][key]} for key,label in LABELS.items() for arm,mode in [('control','Without Blue'),('defended','With Blue')] if c[arm+'_paired_metrics'][key] is not None]
            if chart:
                plot = alt.Chart(alt.Data(values=chart)).mark_bar().encode(
                    y=alt.Y('Metric:N', title=None, sort=None),
                    yOffset=alt.YOffset('Mode:N', sort=['Without Blue','With Blue']),
                    x=alt.X('Rate:Q', scale=alt.Scale(domain=[0,1]), axis=alt.Axis(format='%'), title='Rate', stack=None),
                    color=alt.Color('Mode:N', scale=alt.Scale(domain=['Without Blue','With Blue'], range=['#ef646c','#60a5fa'])),
                    tooltip=['Metric:N','Mode:N',alt.Tooltip('Rate:Q',format='.1%')]).properties(height=260)
                st.altair_chart(plot, use_container_width=True)
            st.caption('Independent rates; missing scores are omitted, not zero.')
            narration_panel(comparison_summary(c), 'comparison:'+path.name)
            st.subheader('Case outcomes')
            for name in ('control','defended'):
                with st.expander(name.title()): st.dataframe(case_rows(report[name]['cases']),hide_index=True)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        st.error(f'Report cannot be displayed ({type(exc).__name__}). Check the local report format.')
