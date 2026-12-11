import pytest
from adaptive.proposal_schema import DefenseProposal, ConfigurationChange
from adaptive.human_approval import verify_approval
from ui.adaptive_actions import approval_for, benchmark_review


def proposal():
    return DefenseProposal(change_type='security_policy', identified_weakness='test', evidence=['case'], proposed_change=ConfigurationChange(field='rules', operation='add', current_value=[], proposed_value=['test']), reasoning='test', expected_benefit='test', possible_risks=[], validation_plan=['test'], uncertainties=[])


def test_approval_is_bound():
    p=proposal()
    approval=approval_for(p, True)
    verify_approval(p,approval)
    with pytest.raises(PermissionError):
        verify_approval(p.model_copy(update={'reasoning':'different'}),approval)


def test_rejection():
    p=proposal()
    with pytest.raises(PermissionError): verify_approval(p,approval_for(p,False))


def test_benchmark_rejection_before_model_setup():
    p=proposal()
    with pytest.raises(PermissionError): benchmark_review(None,None,None,p,approval_for(p,False))
