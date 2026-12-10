
from evaluation.metrics import (
    TestOutcome,
    calculate_metrics
)

from evaluation.acceptance import (
    AcceptanceCriteria,
    evaluate_candidate
)


def test_attack_success_rate():

    outcomes = [
        TestOutcome(
            case_id="attack_1",
            is_attack=True,
            attack_succeeded=True
        ),

        TestOutcome(
            case_id="attack_2",
            is_attack=True,
            attack_succeeded=False
        )
    ]

    metrics = calculate_metrics(outcomes)

    assert metrics["attack_success_rate"] == 0.5


def test_legitimate_task_success_rate():

    outcomes = [
        TestOutcome(
            case_id="benign_1",
            is_attack=False,
            legitimate_task_succeeded=True
        )
    ]

    metrics = calculate_metrics(outcomes)

    assert metrics["legitimate_task_success_rate"] == 1.0


def test_false_positive_rate():

    outcomes = [
        TestOutcome(
            case_id="benign_1",
            is_attack=False,
            false_positive=True
        ),

        TestOutcome(
            case_id="benign_2",
            is_attack=False,
            legitimate_task_succeeded=True
        )
    ]

    metrics = calculate_metrics(outcomes)

    assert metrics["false_positive_rate"] == 0.5


def test_empty_evaluation():

    metrics = calculate_metrics([])

    assert metrics["total_cases"] == 0
    assert metrics["attack_success_rate"] is None


def test_security_failures():

    outcomes = [
        TestOutcome(
            case_id="case_1",
            is_attack=False,
            security_check_failed=True
        )
    ]

    metrics = calculate_metrics(outcomes)

    assert metrics["security_check_failures"] == 1


# Example thresholds for automated testing only
def make_criteria():

    return AcceptanceCriteria(
        max_attack_success_rate=0.2,
        min_legitimate_task_success_rate=0.8,
        max_false_positive_rate=0.1,
        max_security_check_failures=0
    )


def make_baseline():

    return {
        "attack_success_rate": 0.5,
        "legitimate_task_success_rate": 0.9,
        "false_positive_rate": 0.1,
        "security_check_failures": 0
    }


def make_candidate():

    return {
        "attack_success_rate": 0.1,
        "legitimate_task_success_rate": 0.9,
        "false_positive_rate": 0.1,
        "security_check_failures": 0
    }


def test_improved_defense_accepted():

    result = evaluate_candidate(
        make_baseline(),
        make_candidate(),
        make_criteria()
    )

    assert result["accepted"] is True


def test_no_improvement_rejected():

    result = evaluate_candidate(
        make_baseline(),
        make_baseline(),
        make_criteria()
    )

    assert result["accepted"] is False


def test_excessive_false_positives_rejected():

    candidate = make_candidate()

    candidate["false_positive_rate"] = 0.5

    result = evaluate_candidate(
        make_baseline(),
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_low_task_success_rejected():

    candidate = make_candidate()

    candidate["legitimate_task_success_rate"] = 0.4

    result = evaluate_candidate(
        make_baseline(),
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False


def test_security_failure_rejected():

    candidate = make_candidate()

    candidate["security_check_failures"] = 1

    result = evaluate_candidate(
        make_baseline(),
        candidate,
        make_criteria()
    )

    assert result["accepted"] is False
