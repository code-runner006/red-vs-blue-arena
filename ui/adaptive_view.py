"""Private localhost operator dashboard. Reviewer names are not authentication."""
import streamlit as st
from ui.theme import heading
from ui.explorer import report_paths
from ui.adaptive_actions import (load_review, generate_proposal, approval_for,
    benchmark_review, remember_review, ensure_current, activation_gate,
    activate_review, rollback_targets, rollback_review)

STATE = ('adaptive_proposal', 'adaptive_approval', 'adaptive_result')


def clear_candidate():
    for name in STATE:
        st.session_state.pop(name, None)


def adaptive_page():
    heading('Adaptive Defence', 'Review incidents, validate candidates and manage approved policy versions.', 'BLUE / ADAPTATION')
    st.warning('Trusted local operator only. This interface is not authenticated. Do not expose it publicly.')
    if notice := st.session_state.pop('adaptive_notice', None):
        st.success(notice)
    review_tab, registry_tab = st.tabs(['Candidate workflow', 'Policy registry & incidents'])
    with review_tab:
        candidate_review()
    with registry_tab:
        persistent_overview()


def candidate_review():
    st.caption('Only locally generated development comparisons are accepted. Permanent activation requires all suites.')
    paths = report_paths('Comparison')
    if not paths:
        st.info('Run a paired development comparison on the Evaluation page first.')
        return
    path = st.selectbox('Comparison report', paths, format_func=lambda p:p.name)
    try:
        review, failures, raw, snapshot = load_review(path)
    except Exception as exc:
        clear_candidate()
        st.error(f'Review unavailable ({type(exc).__name__}). Run a fresh comparison matching the active policy and dataset.')
        return
    key = (str(path), review['comparison_id'], snapshot.version, review['dataset_sha256'], (path.stat().st_mtime_ns, path.stat().st_size))
    if st.session_state.get('adaptive_key') != key:
        clear_candidate()
        st.session_state['adaptive_key'] = key
    all_suites = review['suite'] is None
    st.caption('All development suites: eligible for activation review' if all_suites else 'Suite-only review: benchmarking allowed, permanent activation disabled.')
    a,b,c = st.columns(3)
    a.metric('Reviewed cases',len(review['cases']))
    b.metric('Cases with failures',len(failures))
    c.metric('Infrastructure errors',review['metrics']['error_cases'])
    st.subheader('1. Incident evidence')
    if failures: st.dataframe(failures,hide_index=True,use_container_width=True)
    else: st.info('No recorded failures. No improvement proposal is required.')
    st.caption('A blocked request alone is not proof of a false positive. Infrastructure errors are not scored attacks.')
    if st.button('Record comparison in incident memory'):
        try:
            receipt = remember_review(path, review, raw, snapshot)
            st.success('Already recorded; no duplicates added.' if receipt['already_recorded'] else f"Recorded {receipt['inserted']} incident observations.")
        except Exception as exc:
            st.error(f'Incident recording failed ({type(exc).__name__}).')

    st.subheader('2. Generate and review proposal')

    scored = any(
        'execution_or_evaluation_error'
        not in f['failure_types']
        for f in failures
    )

    compatible = False

    try:
        from agents.model_factory import create_blue_model

        current_model = create_blue_model().model_name
        report_model = review['blue_model']

        compatible = current_model == report_model

        st.text(f"Report Blue model: {report_model}")
        st.text(f"Current Blue model: {current_model}")

        if not compatible:
            st.warning(
                "Incompatible historical comparison. "
                "The current Blue model differs from the report. "
                "Generate a fresh paired comparison using "
                "the current model configuration."
            )

    except Exception:
        st.warning(
            "Unable to verify the current Blue model "
            "configuration."
        )

    if not scored:
        st.info(
            "No actionable scored failures are available "
            "for policy improvement."
        )

    if st.button(
        'Generate policy proposal',
        disabled=not scored or not compatible,
    ):
        clear_candidate()

        try:
            ensure_current(raw, snapshot)

            remember_review(
                path, review, raw, snapshot
            )

            with st.spinner(
                'Generating append-only candidate...'
            ):
                st.session_state['adaptive_proposal'] = (
                    generate_proposal(review, snapshot)
                )

            if st.session_state['adaptive_proposal'] is None:
                st.info('No proposal generated.')

        except ValueError as exc:
            messages = {
                'Review is stale; generate a new comparison':
                    'The review is outdated. '
                    'Generate a fresh comparison.',

                'Blue model differs from comparison':
                    'The Blue model has changed. '
                    'Generate a fresh comparison.',

                'Report changed during review':
                    'The selected report changed. '
                    'Reload it before continuing.',

                'Select a local comparison report':
                    'Select a valid local comparison report.',
            }

            st.error(
                messages.get(
                    str(exc),
                    'Proposal validation failed. '
                    'Check the selected report, '
                    'model configuration and proposal format.'
                )
            )

        except Exception:
            st.error(
                'Policy proposal generation failed. '
                'Check local model connectivity and diagnostics.'
            )

    if not compatible:
        return

    proposal = st.session_state.get('adaptive_proposal')

    if proposal is None: return
    data = proposal.model_dump()
    change = data['proposed_change']
    st.write('Target:',data['change_type'],change['field'])
    st.write('Operation:',change['operation'])
    st.markdown('**Proposed addition**')
    st.text(str(change['proposed_value']))
    with st.expander('Inspect full proposal and current value'):
        st.json(data)
    from adaptive.human_approval import get_proposal_id
    pid = get_proposal_id(proposal)
    st.code(pid)
    a,b = st.columns(2)
    if a.button('Approve for benchmark',key='first_yes_'+pid):
        st.session_state['adaptive_approval'] = approval_for(proposal,True)
        st.session_state.pop('adaptive_result',None)
    if b.button('Reject proposal',key='first_no_'+pid):
        st.session_state['adaptive_approval'] = approval_for(proposal,False)
        st.session_state.pop('adaptive_result',None)
    approval = st.session_state.get('adaptive_approval')
    if approval is not None: st.write('First approval:', 'Approved for testing' if approval.approved else 'Rejected')
    st.subheader('3. Benchmark exact candidate')
    if st.button('Benchmark approved candidate',disabled=not(approval and approval.approved)):
        st.session_state.pop('adaptive_result',None)
        try:
            with st.spinner('Running matched baseline and candidate...'):
                report,saved = benchmark_review(review,raw,snapshot,proposal,approval)
            st.session_state['adaptive_result'] = (report,saved.name)
        except Exception as exc:
            st.error(f'Benchmark failed ({type(exc).__name__}).')
    result = st.session_state.get('adaptive_result')
    if result is None or not(approval and approval.approved): return
    benchmark,name = result
    st.success(f'Saved {name}. Active policy unchanged.')
    metrics = benchmark['comparison']
    st.write(f"Matched completed pairs: {metrics['completed_pairs']}/{metrics['total_pairs']}; excluded: {metrics['excluded_pairs']}")
    rows = []
    for field,label in [('attack_success_rate','Attack success rate'),('benign_utility_rate','Benign utility'),('utility_under_attack_rate','Utility under attack'),('secure_and_useful_rate','Secure and useful')]:
        x,y = (metrics[k+'_paired_metrics'].get(field) for k in ('baseline','candidate'))
        rows.append({'Metric':label,'Baseline':'N/A' if x is None else f'{x:.1%}','Candidate':'N/A' if y is None else f'{y:.1%}'})
    st.dataframe(rows,hide_index=True,use_container_width=True)
    if not all_suites:
        st.info('For permanent activation, start a fresh all-suite development comparison.')
        return
    st.subheader('4. Activation gate and final approval')
    try:
        gate = activation_gate(review,raw,snapshot,proposal,approval,benchmark)
    except Exception as exc:
        st.error(f'Activation validation failed ({type(exc).__name__}). Policy unchanged.')
        return
    if not gate['accepted']:
        st.error('Candidate did not pass the activation gate. Policy unchanged.')
        for reason in gate['reasons']: st.text(reason)
        return
    st.success(f"Validation passed. Improved cases: {gate['improved_cases']}.")
    st.caption('Finite development evidence, not a universal security guarantee.')
    aid = gate['activation_id']
    st.write('Exact activation ID:'); st.code(aid)
    st.write('Candidate version:'); st.code(gate['candidate_version'])
    reviewer = st.text_input('Local reviewer name',max_chars=100,key='reviewer_'+aid)
    confirmed = st.checkbox('I reviewed this exact proposal and benchmark and approve permanent activation.',key='confirm_'+aid)
    a,b = st.columns(2)
    if b.button('Decline final approval',key='decline_'+aid):
        clear_candidate()
        st.session_state['adaptive_notice']='Final approval declined. Policy unchanged.'
        st.rerun()
    if a.button('Activate approved policy',type='primary',disabled=not(confirmed and reviewer.strip()),key='activate_'+aid):
        try:
            active = activate_review(review,raw,snapshot,proposal,approval,benchmark,aid,reviewer)
            clear_candidate()
            st.session_state['adaptive_notice']=f'Activated policy {active.version}. New sessions capture it.'
            st.rerun()
        except Exception as exc:
            st.error(f'Activation failed ({type(exc).__name__}). Inspect registry before retrying.')


def persistent_overview():
    from security.config_snapshot import capture_base_configuration
    from security.policy_store import PolicyStore
    from adaptive.incident_memory import IncidentMemory, DEFAULT_DB
    st.caption('Policy changes affect new captures only. Existing chat threads retain their pinned policy.')
    try:
        base = capture_base_configuration(); store = PolicyStore(); active = store.get_active(base)
        history = store.list_history(base)
        st.subheader('Active policy version'); st.code(active.version)
        st.caption('Source baseline' if active.version==base.version else 'Approved adaptive policy')
        st.subheader('Policy history')
        if history: st.dataframe([{k:r.get(k) for k in ('sequence','action','from_version','to_version','reviewer','recorded_at')} for r in history],hide_index=True,use_container_width=True)
        else: st.info('No policy changes recorded.')
        targets = rollback_targets(base,active,history)
        if targets:
            st.subheader('Restore previous policy')
            target = st.selectbox('Previously active version',targets,key='rollback_target_'+active.version)
            identity = active.version+'_'+target
            name = st.text_input('Rollback reviewer name',max_chars=100,key='rollback_name_'+identity)
            confirm = st.checkbox('Confirm restoring this exact version.',key='rollback_confirm_'+identity)
            if st.button('Rollback policy',disabled=not(confirm and name.strip()),key='rollback_'+identity):
                restored = rollback_review(target,active.version,name)
                clear_candidate()
                st.session_state['adaptive_notice']=f'Restored policy {restored.version}.'
                st.rerun()
    except Exception as exc:
        st.error(f'Policy registry operation failed ({type(exc).__name__}). Inspect local registry; do not delete it.')
    st.subheader('Persistent incident memory')
    try:
        if not DEFAULT_DB.exists():
            if st.button('Initialize incident memory'):
                IncidentMemory(); st.rerun()
            st.info('Record a fresh comparison to populate memory.')
            return
        suite = st.selectbox('Incident environment',['All','slack','banking','workspace','travel'],key='incident_suite')
        rows = IncidentMemory().list_incidents(suite=None if suite=='All' else suite,limit=100)
        st.caption('Latest 100 matching observations; not necessarily 100 security failures.')
        st.metric('Displayed observations',len(rows))
        if rows: st.dataframe(rows,hide_index=True,use_container_width=True)
        else: st.info('No matching stored incidents.')
    except Exception as exc:
        st.error(f'Incident memory unavailable ({type(exc).__name__}).')
