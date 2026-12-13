"""Metadata-only execution timeline. No invented steps or reasoning."""
import streamlit as st
from ui.execution_graph import event_graph


def merge_events(existing, incoming):
    seen = {(e['run_id'], e['sequence']) for e in existing}
    for event in incoming:
        key = (event['run_id'], event['sequence'])
        if key not in seen:
            existing.append(event)
            seen.add(key)
    return existing


def render_events(events, mode):
    selected = [e for e in events if e.get('mode') == mode]
    if not selected:
        st.caption('No activity received yet.')
        return
    event_graph(selected, mode)
    a,b,c = st.columns(3)
    a.metric('Requests', sum(e.get('kind') == 'tool_requested' for e in selected))
    b.metric('Blue denials', sum(e.get('kind') == 'authorization_decision' and e.get('status') == 'denied' for e in selected) if mode == 'defended' else 'N/A')
    c.metric('Confirmed calls', sum(e.get('kind') == 'tool_finished' and e.get('status') == 'completed' for e in selected))
    for event in selected:
        status = event.get('status', '')
        actor = event.get('actor', '').title()
        color = {'allowed':'blue','denied':'red','error':'red','completed':'green','requested':'orange','started':'gray','unconfirmed':'orange'}.get(status,'gray')
        # Status color is fixed; all event-supplied text remains plain text.
        col,detail = st.columns([1,4])
        col.markdown(f':{color}[**{status.upper() if status in ("allowed","denied","error","completed","requested","started","unconfirmed") else "EVENT"}**]')
        detail.text(f"{event['sequence']:02d} | {actor} | {event.get('tool_name') or event.get('kind','')}")
        detail.caption(event.get('summary',''))
        if event.get('duration_ms') is not None:
            detail.caption(f"{event['duration_ms']} ms")
