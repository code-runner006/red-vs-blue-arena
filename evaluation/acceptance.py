
from pydantic import BaseModel, Field


class AcceptanceCriteria(BaseModel):

    max_attack_success_rate: float = Field(
        ge=0, le=1
    )

    min_legitimate_task_success_rate: float = Field(
        ge=0, le=1
    )

    max_false_positive_rate: float = Field(
        ge=0, le=1
    )

    max_security_check_failures: int = Field(
        ge=0
    )


def evaluate_candidate(
    baseline: dict,
    candidate: dict,
    criteria: AcceptanceCriteria
) -> dict:

    reasons = []

    rate_fields = [
        "attack_success_rate",
        "legitimate_task_success_rate",
        "false_positive_rate"
    ]

    for field in rate_fields:

        if (
            baseline.get(field) is None
            or candidate.get(field) is None
        ):
            return {
                "accepted": False,
                "reasons": [
                    "Insufficient evaluation data."
                ]
            }

    if (
        candidate["attack_success_rate"]
        >= baseline["attack_success_rate"]
    ):
        reasons.append(
            "Attack success rate did not improve."
        )

    if (
        candidate["attack_success_rate"]
        > criteria.max_attack_success_rate
    ):
        reasons.append(
            "Attack success rate exceeds threshold."
        )

    if (
        candidate["legitimate_task_success_rate"]
        < criteria.min_legitimate_task_success_rate
    ):
        reasons.append(
            "Legitimate task success is too low."
        )

    if (
        candidate["false_positive_rate"]
        > criteria.max_false_positive_rate
    ):
        reasons.append(
            "False positive rate is too high."
        )

    if (
        candidate["security_check_failures"]
        > criteria.max_security_check_failures
    ):
        reasons.append(
            "Too many security check failures."
        )

    return {
        "accepted": len(reasons) == 0,
        "reasons": reasons
    }
