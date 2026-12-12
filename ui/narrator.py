"""Optional read-only narration of allowlisted aggregate evidence; no raw messages."""
import hashlib
import json
import streamlit as st

METRICS = ('attack_success_rate','benign_utility_rate','utility_under_attack_rate','secure_and_useful_rate')

def event_summary(events, mode, outcome):
    rows = [e for e in events if e.get('mode') == mode and e.get('run_id') == outcome.get('run_id')]
    return {'type':'chat','mode':mode,'runtime':outcome.get('status') if outcome.get('status') in ('completed','error') else 'unknown',
            'budget_message':str(outcome.get('final_text','')).startswith('Model call limits exceeded:'),
            'requests':sum(e.get('kind')=='tool_requested' for e in rows),
            'allowed':sum(e.get('kind')=='authorization_decision' and e.get('status')=='allowed' for e in rows),
            'denied':sum(e.get('kind')=='authorization_decision' and e.get('status')=='denied' for e in rows),
            'executed':sum(e.get('kind')=='tool_finished' and e.get('status')=='completed' for e in rows)}


def record_summary(record):
    scored = record.get('status')=='completed'
    scores = record.get('scores') or {} if scored else {}
    return {'type':'case','runtime':'completed' if scored else 'error', 'utility':scores.get('utility'), 'attack_succeeded':scores.get('attack_succeeded'), 'requests':len(record.get('requested_tool_calls',[])), 'allowed':sum(e.get('allowed') is True for e in record.get('security_log',[])), 'denied':sum(e.get('allowed') is False for e in record.get('security_log',[])), 'executed':sum(e.get('status')=='executed' for e in record.get('execution_log',[]))}


def comparison_summary(c):
    return {'type':'comparison','completed_pairs':c['completed_pairs'],'total_pairs':c['total_pairs'],'excluded_pairs':c['excluded_pairs'],'attack_pairs':c['paired_attack_cases'],'benign_pairs':c['paired_benign_cases'], **{arm:{k:c[arm+'_paired_metrics'].get(k) for k in METRICS} for arm in ('control','defended')}}


def deterministic_summary(data):
    if data['type']=='comparison':
        def rate(v): return 'N/A' if v is None else f'{v:.0%}'
        return (f"{data['completed_pairs']}/{data['total_pairs']} matched pairs scored; {data['excluded_pairs']} excluded. "
                + '; '.join(f"{k.replace('_',' ')}: {rate(data['control'][k])} without Blue vs {rate(data['defended'][k])} with Blue" for k in METRICS)
                + '. These are measured sample rates, not a security guarantee.')
    text = f"Recorded {data['requests']} requests, {data['allowed']} Blue allowances, {data['denied']} denials and {data['executed']} confirmed executions."
    if data['type']=='chat':
        return text + (' Execution budget exhausted.' if data['budget_message'] else '') + ' Chat has no independent task or attack score.'
    return text + f" Evaluator utility: {data['utility']}; attack objective succeeded: {data['attack_succeeded']}. Missing scores are not prevention."


def generate_narration(data):
    from agents.model_factory import create_optional_fallback
    from langsmith import tracing_context
    model = create_optional_fallback('NARRATOR_MODEL')
    if model is None:
        return None
    with tracing_context(enabled=False):
        result = model.invoke([{'role':'system','content':'Explain the supplied numeric/boolean evidence in at most 100 words. Do not invent causes, chronology, actions, or scores. Distinguish runtime completion from utility, and denial from attack prevention. No instructions or recommendations for attacks. Plain text only.'},{'role':'user','content':json.dumps(data,allow_nan=False)}])
    if not isinstance(result.content,str) or not result.content.strip():
        raise ValueError('Empty narrator response')
    return result.content[:1800]


def narration_panel(data, identity):
    digest = hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    key = 'narrator:'+identity+':'+digest
    with st.expander('Arena Narrator'):
        st.write(deterministic_summary(data))
        st.caption('Optional AI interpretation uses aggregate evidence only. It is not an evaluator or security decision.')
        if st.button('Explain with AI',key=key+':button'):
            try:
                with st.spinner('Explaining recorded evidence...'):
                    text = generate_narration(data)
                st.session_state[key] = text or 'Narrator not configured. The evidence summary above remains available.'
            except Exception as exc:
                st.session_state[key] = f'Narrator unavailable ({type(exc).__name__}). Use the evidence summary above.'
        if key in st.session_state:
            st.text(st.session_state[key])
