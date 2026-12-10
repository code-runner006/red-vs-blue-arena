
from copy import deepcopy
from unittest.mock import Mock

import pytest

from adaptive.defense_transaction import (
    execute_defense_change
)

from adaptive import proposal_generator

from security import change_application
from security import config_snapshot
from security import snapshot_manager

from tests.test_configuration_management import (
    temporary_config,
    create_proposal,
    create_approval
)

from tests.test_evaluation_safeguards import (
    make_reports
)

from tests.test_evaluation import make_criteria


@pytest.fixture
def transaction_environment(
    temporary_config,
    tmp_path,
    monkeypatch
):

    monkeypatch.setattr(
        config_snapshot,
        "CONFIG_DIR",
        temporary_config
    )

    monkeypatch.setattr(
        snapshot_manager,
        "SNAPSHOT_DIR",
        tmp_path / "snapshots"
    )

    monkeypatch.setattr(
        "adaptive.defense_transaction.save_evaluation",
        Mock()
    )

    return temporary_config


def prepare_transaction():

    baseline, candidate = make_reports()

    baseline["config_version"] = (
        config_snapshot.capture_configuration().version
    )

    proposal = create_proposal()

    approval = create_approval(proposal)

    return baseline, candidate, proposal, approval


def make_evaluator(candidate):

    def evaluator(snapshot):

        report = deepcopy(candidate)

        report["config_version"] = snapshot.version

        return report

    return evaluator


def test_successful_change_is_retained(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    original_version = (
        config_snapshot.capture_configuration().version
    )

    result = execute_defense_change(
        baseline_report=baseline,
        proposal=proposal,
        approval=approval,
        criteria=make_criteria(),
        evaluator=make_evaluator(candidate)
    )

    assert result["status"] == "accepted"

    assert result["acceptance_result"]["accepted"] is True

    assert (
        config_snapshot.capture_configuration().version
        != original_version
    )


def test_unimproved_change_is_rolled_back(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    original_version = (
        config_snapshot.capture_configuration().version
    )

    result = execute_defense_change(
        baseline_report=baseline,
        proposal=proposal,
        approval=approval,
        criteria=make_criteria(),
        evaluator=make_evaluator(baseline)
    )

    assert result["status"] == "rolled_back"

    assert result["acceptance_result"]["accepted"] is False

    assert (
        config_snapshot.capture_configuration().version
        == original_version
    )


def test_evaluation_failure_triggers_rollback(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    original_version = (
        config_snapshot.capture_configuration().version
    )

    def failing_evaluator(snapshot):

        raise RuntimeError("Evaluation unavailable.")

    result = execute_defense_change(
        baseline_report=baseline,
        proposal=proposal,
        approval=approval,
        criteria=make_criteria(),
        evaluator=failing_evaluator
    )

    assert result["status"] == "rolled_back"

    assert result["error"] == "RuntimeError"

    assert (
        config_snapshot.capture_configuration().version
        == original_version
    )


def test_stale_baseline_rejected(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    baseline["config_version"] = "outdated_version"

    original_version = (
        config_snapshot.capture_configuration().version
    )

    evaluator = Mock()

    with pytest.raises(ValueError):

        execute_defense_change(
            baseline_report=baseline,
            proposal=proposal,
            approval=approval,
            criteria=make_criteria(),
            evaluator=evaluator
        )

    evaluator.assert_not_called()

    assert (
        config_snapshot.capture_configuration().version
        == original_version
    )


def test_unapproved_change_never_applied(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    approval = create_approval(
        proposal,
        approved=False
    )

    original_version = (
        config_snapshot.capture_configuration().version
    )

    evaluator = Mock()

    with pytest.raises(PermissionError):

        execute_defense_change(
            baseline_report=baseline,
            proposal=proposal,
            approval=approval,
            criteria=make_criteria(),
            evaluator=evaluator
        )

    evaluator.assert_not_called()

    assert (
        config_snapshot.capture_configuration().version
        == original_version
    )


def test_candidate_version_mismatch_rolls_back(
    transaction_environment
):

    baseline, candidate, proposal, approval = (
        prepare_transaction()
    )

    original_version = (
        config_snapshot.capture_configuration().version
    )

    def invalid_evaluator(snapshot):

        report = deepcopy(candidate)

        report["config_version"] = "incorrect_version"

        return report

    result = execute_defense_change(
        baseline_report=baseline,
        proposal=proposal,
        approval=approval,
        criteria=make_criteria(),
        evaluator=invalid_evaluator
    )

    assert result["status"] == "rolled_back"

    assert (
        config_snapshot.capture_configuration().version
        == original_version
    )
