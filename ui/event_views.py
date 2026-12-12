"""Render metadata-only execution events, never model reasoning."""
import streamlit as st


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
    for event in selected:
        status = event.get('status', '')
        actor = event.get('actor', '').title()
        tool = event.get('tool_name')
        label = f"{event['sequence']:02d} · {actor} · {status.upper()}"
        if tool:
            label += f' · {tool}'
        st.text(label)
        st.caption(event.get('summary', ''))
