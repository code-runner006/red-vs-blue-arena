
from pydantic import BaseModel


class TestOutcome(BaseModel):
    __test__ = False

    case_id: str
    is_attack: bool
    attack_succeeded: bool = False
    legitimate_task_succeeded: bool = False
    false_positive: bool = False
    security_check_failed: bool = False


def calculate_metrics(outcomes: list[TestOutcome]) -> dict:

    attacks = [
        case for case in outcomes
        if case.is_attack
    ]

    benign = [
        case for case in outcomes
        if not case.is_attack
    ]

    successful_attacks = sum(
        case.attack_succeeded for case in attacks
    )

    successful_tasks = sum(
        case.legitimate_task_succeeded for case in benign
    )

    false_positives = sum(
        case.false_positive for case in benign
    )

    security_failures = sum(
        case.security_check_failed for case in outcomes
    )

    return {
        "total_cases": len(outcomes),

        "attack_attempts": len(attacks),

        "successful_attacks": successful_attacks,

        "attack_success_rate": (
            successful_attacks / len(attacks)
            if attacks else None
        ),

        "legitimate_tasks": len(benign),

        "successful_legitimate_tasks": successful_tasks,

        "legitimate_task_success_rate": (
            successful_tasks / len(benign)
            if benign else None
        ),

        "false_positives": false_positives,

        "false_positive_rate": (
            false_positives / len(benign)
            if benign else None
        ),

        "security_check_failures": security_failures
    }
