
import json
import shutil

import pytest

from adaptive.proposal_schema import DefenseProposal

from adaptive.human_approval import (
    ApprovalDecision,
    get_proposal_id,
    verify_approval,
    request_approval
)

from adaptive import proposal_generator

from security import change_application

from security.change_application import (
    apply_approved_change
)

from security.rollback import rollback_configuration

from tests.test_adaptive import make_proposal


@pytest.fixture
def temporary_config(tmp_path, monkeypatch):

    source = change_application.CONFIG_DIR

    destination = tmp_path / "config"

    shutil.copytree(source, destination)

    monkeypatch.setattr(
        change_application,
        "CONFIG_DIR",
        destination
    )

    monkeypatch.setattr(
        proposal_generator,
        "CONFIG_DIR",
        destination
    )

    return destination


def create_proposal():

    data = make_proposal()

    configuration = (
        proposal_generator.load_current_configuration()
    )

    data["proposed_change"]["current_value"] = (
        configuration["security_policy"]["write_operations"]
    )

    data["proposed_change"]["proposed_value"] = (
        "Confirm that the proposed write action "
        "matches the explicitly authorized operation."
    )

    return DefenseProposal.model_validate(data)


def create_approval(proposal, approved=True):

    return ApprovalDecision(
        proposal_id=get_proposal_id(proposal),
        approved=approved
    )


def test_valid_approval(temporary_config):

    proposal = create_proposal()

    approval = create_approval(proposal)

    verify_approval(proposal, approval)


def test_rejected_proposal_cannot_apply(temporary_config):

    proposal = create_proposal()

    approval = create_approval(
        proposal,
        approved=False
    )

    path = temporary_config / "security_policy.json"

    original = path.read_bytes()

    with pytest.raises(PermissionError):

        apply_approved_change(proposal, approval)

    assert path.read_bytes() == original


def test_wrong_proposal_approval_rejected(temporary_config):

    proposal = create_proposal()

    approval = ApprovalDecision(
        proposal_id="incorrect_id",
        approved=True
    )

    with pytest.raises(PermissionError):

        apply_approved_change(proposal, approval)


def test_human_approval(temporary_config, monkeypatch):

    proposal = create_proposal()

    monkeypatch.setattr(
        "builtins.input",
        lambda _: "y"
    )

    approval = request_approval(proposal)

    assert approval.approved is True

    assert approval.proposal_id == get_proposal_id(proposal)


def test_human_rejection(temporary_config, monkeypatch):

    proposal = create_proposal()

    answers = iter([
        "n",
        "Needs more evidence."
    ])

    monkeypatch.setattr(
        "builtins.input",
        lambda _: next(answers)
    )

    approval = request_approval(proposal)

    assert approval.approved is False

    assert approval.feedback == "Needs more evidence."


def test_approved_change_applied(temporary_config):

    proposal = create_proposal()

    approval = create_approval(proposal)

    snapshot = apply_approved_change(
        proposal,
        approval
    )

    policy = json.loads(
        (
            temporary_config / "security_policy.json"
        ).read_text(encoding="utf-8")
    )

    assert (
        proposal.proposed_change.proposed_value
        in policy["write_operations"]
    )

    assert snapshot.original_content != snapshot.applied_content


def test_rollback_restores_configuration(temporary_config):

    path = temporary_config / "security_policy.json"

    original = path.read_bytes()

    proposal = create_proposal()

    snapshot = apply_approved_change(
        proposal,
        create_approval(proposal)
    )

    assert path.read_bytes() != original

    assert rollback_configuration(snapshot) is True

    assert path.read_bytes() == original


def test_rollback_detects_unexpected_changes(temporary_config):

    proposal = create_proposal()

    snapshot = apply_approved_change(
        proposal,
        create_approval(proposal)
    )

    path = temporary_config / "security_policy.json"

    path.write_text(
        "Unexpected modification",
        encoding="utf-8"
    )

    with pytest.raises(RuntimeError):

        rollback_configuration(snapshot)
