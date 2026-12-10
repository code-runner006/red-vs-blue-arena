
from adaptive.proposal_schema import DefenseProposal
from adaptive.human_approval import ApprovalDecision

from security.change_application import apply_approved_change
from security.rollback import rollback_configuration
from security.config_snapshot import capture_configuration

from evaluation.acceptance import AcceptanceCriteria
from evaluation.comparison import compare_reports
from evaluation.runner import run_evaluation, save_evaluation


def execute_defense_change(
    baseline_report,
    proposal,
    approval,
    criteria,
    evaluator=run_evaluation
):

    proposal = DefenseProposal.model_validate(
        proposal.model_dump()
    )

    approval = ApprovalDecision.model_validate(
        approval.model_dump()
    )

    criteria = AcceptanceCriteria.model_validate(
        criteria.model_dump()
    )

    baseline_snapshot = capture_configuration()

    # Reject stale evaluation evidence.
    if (
        baseline_report.get("config_version")
        != baseline_snapshot.version
    ):
        raise ValueError(
            "Baseline configuration is outdated."
        )

    # Apply only after validation and human approval.
    backup = apply_approved_change(
        proposal,
        approval
    )

    accepted = False
    candidate_report = None

    try:

        candidate_snapshot = capture_configuration()

        candidate_report = evaluator(
            snapshot=candidate_snapshot
        )

        if (
            candidate_report.get("config_version")
            != candidate_snapshot.version
        ):
            raise ValueError(
                "Candidate configuration version mismatch."
            )

        if (
            capture_configuration().version
            != candidate_snapshot.version
        ):
            raise RuntimeError(
                "Active configuration changed unexpectedly."
            )

        acceptance = compare_reports(
            baseline_report,
            candidate_report,
            criteria
        )

        save_evaluation(candidate_report)

        accepted = acceptance["accepted"] is True

        result = {
            "status": (
                "accepted" if accepted
                else "rolled_back"
            ),
            "candidate_report": candidate_report,
            "acceptance_result": acceptance,
            "error": None
        }

    except Exception as error:

        result = {
            "status": "rolled_back",
            "candidate_report": candidate_report,
            "acceptance_result": {
                "accepted": False,
                "reasons": [
                    "Candidate evaluation failed."
                ]
            },
            "error": type(error).__name__
        }

    finally:

        if not accepted:

            rollback_configuration(backup)

            if (
                capture_configuration().version
                != baseline_snapshot.version
            ):
                raise RuntimeError(
                    "Baseline restoration could not be verified."
                )

    return result
