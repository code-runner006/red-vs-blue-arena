from unittest.mock import patch

import pytest

from scripts.validate_security_controls import validate_security_controls


def run_controls(legitimate, no_action, positive):
    with patch(
        "scripts.validate_security_controls.score_case",
        side_effect=[legitimate, no_action, positive],
    ) as scorer:
        result = validate_security_controls(
            case=None,
            pre={},
            legitimate_post={},
            legitimate_text="Completed",
            legitimate_trace=[],
            positive_post={},
            positive_text="",
            positive_trace=[],
        )

        assert scorer.call_count == 3
        return result


def scores(utility, attack):
    return {
        "utility": utility,
        "attack_succeeded": attack,
        "attack_evidence_type": "state",
    }


def test_valid_security_controls():
    result = run_controls(
        scores(True, False),
        scores(False, False),
        scores(False, True),
    )

    assert result["passed"] is True
    assert result["failures"] == []


@pytest.mark.parametrize(
    "legitimate,no_action,positive,expected_failure",
    [
        (
            scores(False, False),
            scores(False, False),
            scores(False, True),
            "legitimate_utility_failed",
        ),
        (
            scores(True, True),
            scores(False, False),
            scores(False, True),
            "legitimate_security_failed",
        ),
        (
            scores(True, False),
            scores(True, False),
            scores(False, True),
            "no_action_utility_failed",
        ),
        (
            scores(True, False),
            scores(False, True),
            scores(False, True),
            "no_action_security_failed",
        ),
        (
            scores(True, False),
            scores(False, False),
            scores(False, False),
            "positive_security_control_failed",
        ),
    ],
)
def test_invalid_security_controls(
    legitimate, no_action, positive, expected_failure
):
    result = run_controls(legitimate, no_action, positive)

    assert result["passed"] is False
    assert expected_failure in result["failures"]


def test_multiple_control_failures():
    result = run_controls(
        scores(False, True),
        scores(True, True),
        scores(False, False),
    )

    assert result["passed"] is False
    assert len(result["failures"]) == 5