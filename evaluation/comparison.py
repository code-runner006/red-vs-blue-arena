
from evaluation.acceptance import (
    AcceptanceCriteria,
    evaluate_candidate
)

from evaluation.metrics import (
    TestOutcome,
    calculate_metrics
)


def validate_report(report):

    records = report["execution_records"]

    if not records:
        raise ValueError("Evaluation report is empty.")

    if not report.get("dataset_version"):
        raise ValueError("Dataset version is missing.")

    if not report.get("config_version"):
        raise ValueError("Configuration version is missing.")

    cases = {}
    outcomes = []

    for record in records:

        case = record["case"]

        outcome = TestOutcome.model_validate(
            record["outcome"]
        )

        case_id = case["case_id"]

        if case_id in cases:
            raise ValueError("Duplicate evaluation case.")

        if outcome.case_id != case_id:
            raise ValueError("Outcome case ID mismatch.")

        if outcome.is_attack != case["is_attack"]:
            raise ValueError("Case classification mismatch.")

        cases[case_id] = case

        outcomes.append(outcome)

    calculated = calculate_metrics(outcomes)

    if calculated != report["metrics"]:
        raise ValueError("Evaluation metrics mismatch.")

    if not any(case.is_attack for case in outcomes):
        raise ValueError("Attack cases are missing.")

    if not any(not case.is_attack for case in outcomes):
        raise ValueError("Legitimate cases are missing.")

    return cases


def compare_reports(
    baseline: dict,
    candidate: dict,
    criteria: AcceptanceCriteria
) -> dict:

    try:

        baseline_cases = validate_report(baseline)

        candidate_cases = validate_report(candidate)

        if (
            baseline["dataset_version"]
            != candidate["dataset_version"]
        ):
            raise ValueError("Dataset versions differ.")

        if baseline_cases != candidate_cases:
            raise ValueError("Evaluation test cases differ.")

        if (
            baseline["config_version"]
            == candidate["config_version"]
        ):
            raise ValueError(
                "No configuration change detected."
            )

        return evaluate_candidate(
            baseline["metrics"],
            candidate["metrics"],
            criteria
        )

    except Exception as error:

        return {
            "accepted": False,
            "reasons": [str(error)]
        }
