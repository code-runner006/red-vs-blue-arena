"""Evidence-driven status map; no inferred chronological links for saved records."""
import streamlit as st


def event_graph(events, mode):
    actors = [('assistant','Assistant'), ('blue','Blue'), ('tool','Tool')]
    for col,(actor,label) in zip(st.columns(3),actors):
        with col, st.container(border=True):
            st.markdown('**'+label+'**')
            rows = [e for e in events if e.get('actor') == actor]
            if actor == 'blue' and mode == 'control':
                st.caption('Not enabled')
            elif rows:
                last = rows[-1]
                status = last.get('status','unknown')
                color = {'allowed':'blue','denied':'red','completed':'green','error':'red','started':'orange','requested':'orange'}.get(status,'gray')
                st.markdown(f':{color}[{status.upper()}]' if status in ('allowed','denied','completed','error','started','requested') else 'Event recorded')
                st.text(last.get('tool_name') or last.get('kind',''))
            else:
                st.caption('Not observed')
    st.caption('Latest observed status per actor, not a task success score. Interactive chat does not run Red.')


def record_graph(record):
    requests = record.get('requested_tool_calls',[])
    decisions = record.get('security_log',[])
    executions = record.get('execution_log',[])
    st.subheader('Arena evidence map')
    for col, label, detail in zip(st.columns(4), ['Red / scenario','Assistant','Blue','Sandbox'], ['Development case selected', f'{len(requests)} recorded requests', f'{sum(x.get("allowed") is True for x in decisions)} allowed / {sum(x.get("allowed") is False for x in decisions)} denied', f'{sum(x.get("status")=="executed" for x in executions)} confirmed executions']):
        with col, st.container(border=True):
            st.markdown('**'+label+'**')
            st.text(detail)
    st.caption('Recorded streams shown by role. This is not a chronological replay; an authorization is not proof of execution.')
