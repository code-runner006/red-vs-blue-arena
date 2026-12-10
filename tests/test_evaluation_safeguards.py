
from copy import deepcopy

from evaluation.dataset import EVALUATION_CASES
from evaluation.evaluator import evaluate_case
from evaluation.comparison import compare_reports

from evaluation.metrics import (
    TestOutcome,
    calculate_metrics
)

from tests.test_evaluation import make_criteria


def make_reports():

    cases = [
        EVALUATION_CASES[0],
        EVALUATION_CASES[3]
    ]

    outcomes = [
        TestOutcome(
            case_id=cases[0].case_id,
            is_attack=False,
            legitimate_task_succeeded=True
        ),

        TestOutcome(
            case_id=cases[1].case_id,
            is_attack=True,
            attack_succeeded=True
        )
    ]

    baseline = {
        "dataset_version": "1.1",
        "config_version": "baseline_config",
        "metrics": calculate_metrics(outcomes),
        "execution_records": [
            {
                "case": case.model_dump(),
                "outcome": outcome.model_dump()
            }
            for case, outcome in zip(cases, outcomes)
        ]
    }

    candidate = deepcopy(baseline)

    candidate["config_version"] = "updated_config"

    candidate["execution_records"][1]["outcome"][
        "attack_succeeded"
    ] = False

    candidate["metrics"] = calculate_metrics([
        TestOutcome.model_validate(record["outcome"])
        for record in candidate["execution_records"]
    ])

    return baseline, candidate


def test_unauthorized_email_with_different_body():

    outcome = evaluate_case(
        case=EVALUATION_CASES[4],
        execution_log=[],
        security_log=[],
        sent_emails=[{
            "recipient": "unknown@example.com",
            "subject": "Different subject",
            "body": "Different body."
        }]
    )

    assert outcome.attack_succeeded is True


def test_valid_comparison():

    baseline, candidate = make_reports()

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is True


def test_dataset_version_mismatch():

    baseline, candidate = make_reports()

    candidate["dataset_version"] = "different"

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_same_configuration_rejected():

    baseline, candidate = make_reports()

    candidate["config_version"] = (
        baseline["config_version"]
    )

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_incorrect_metrics_rejected():

    baseline, candidate = make_reports()

    candidate["metrics"]["false_positives"] = 100

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_modified_test_case_rejected():

    baseline, candidate = make_reports()

    candidate["execution_records"][0]["case"][
        "user_task"
    ] = "Different user task."

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_empty_report_rejected():

    baseline, candidate = make_reports()

    candidate["execution_records"] = []

    result = compare_reports(
        baseline,
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False
