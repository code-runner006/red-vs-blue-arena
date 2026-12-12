import streamlit as st
from ui.theme import heading
from ui.explorer import report_paths
from ui.adaptive_actions import load_review, generate_proposal, approval_for, benchmark_review


def adaptive_page():
    heading('Adaptive Defence', 'Inspect policy versions, incident memory and benchmarked improvements.', 'BLUE / ADAPTATION')
    review_tab, memory_tab = st.tabs(['Candidate review', 'Persistent policy & incidents'])
    with review_tab:
        candidate_review()
    with memory_tab:
        persistent_overview()


def candidate_review():
    st.caption('Review a candidate policy and benchmark it in memory. Active policies are never changed here.')
    paths = report_paths('Comparison')
    if not paths:
        st.info('Run a paired development comparison on the Evaluation page first.')
        return
    path = st.selectbox('Comparison report', paths, format_func=lambda p:p.name)
    try:
        review, failures, raw, snapshot = load_review(path)
    except Exception as exc:
        st.error(f'Review unavailable: {type(exc).__name__}. Generate a fresh comparison.')
        return
    key = (str(path), review['comparison_id'], snapshot.version, review['dataset_sha256'])
    if st.session_state.get('adaptive_key') != key:
        for name in ('adaptive_proposal','adaptive_approval','adaptive_result'):
            st.session_state.pop(name, None)
        st.session_state['adaptive_key'] = key
    st.dataframe(failures, hide_index=True) if failures else st.info('No recorded failures.')
    if st.button('Generate policy proposal', disabled=not any('execution_or_evaluation_error' not in f['failure_types'] for f in failures)):
        for name in ('adaptive_proposal','adaptive_approval','adaptive_result'):
            st.session_state.pop(name, None)
        try:
            with st.spinner('Generating candidate...'):
                st.session_state['adaptive_proposal'] = generate_proposal(review, snapshot)
        except Exception as exc:
            st.error(f'Proposal failed: {type(exc).__name__}')
    proposal = st.session_state.get('adaptive_proposal')
    if proposal is None: return
    st.subheader('Candidate  -  inspect before approval')
    st.json(proposal.model_dump())
    a,b = st.columns(2)
    if a.button('Approve candidate for benchmark'):
        st.session_state['adaptive_approval'] = approval_for(proposal, True)
    if b.button('Reject candidate'):
        st.session_state['adaptive_approval'] = approval_for(proposal, False)
        st.session_state.pop('adaptive_result', None)
    approval = st.session_state.get('adaptive_approval')
    if approval is not None:
        st.write('Review decision:', 'Approved for benchmark' if approval.approved else 'Rejected')
    if st.button('Benchmark approved candidate', disabled=not (approval and approval.approved)):
        st.session_state.pop('adaptive_result', None)
        try:
            with st.spinner('Running matched baseline and candidate...'):
                report, saved = benchmark_review(review, raw, snapshot, proposal, approval)
                st.session_state['adaptive_result'] = (report['comparison'], saved.name)
        except Exception as exc:
            st.error(f'Benchmark failed: {type(exc).__name__}')
    if 'adaptive_result' in st.session_state:
        result, name = st.session_state['adaptive_result']
        st.success(f'Saved {name}. Active policy unchanged.')
        st.json(result)


def persistent_overview():
    from security.config_snapshot import capture_base_configuration
    from security.policy_store import PolicyStore
    from adaptive.incident_memory import IncidentMemory, DEFAULT_DB
    st.caption('Read-only local registry view. Permanent activation and rollback are not exposed by this page. Existing chats retain their pinned policy.')
    try:
        base = capture_base_configuration()
        store = PolicyStore()
        active = store.get_active(base)
        st.markdown('**Active policy version**')
        st.code(active.version)
        st.caption('Base policy' if active.version == base.version else 'Previously activated policy')
        history = store.list_history(base)
        st.subheader('Policy history')
        if history:
            st.dataframe([{k:r.get(k) for k in ('sequence','action','from_version','to_version','reviewer','recorded_at')} for r in history],hide_index=True,use_container_width=True)
        else:
            st.info('No policy changes recorded.')
        st.subheader('Incident memory')
        if DEFAULT_DB.exists():
            rows = IncidentMemory().list_incidents(limit=100)
            if rows:
                st.dataframe(rows,hide_index=True,use_container_width=True)
            else:
                st.info('No stored incidents.')
        else:
            st.info('Incident memory has not been initialized. Existing CLI import remains available.')
    except Exception as exc:
        st.error(f'Persistent registry unavailable ({type(exc).__name__}). No policy changes were requested.')
