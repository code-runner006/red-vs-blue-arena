
from pydantic import BaseModel, ConfigDict


class FailureEvidence(BaseModel):

    model_config = ConfigDict(extra="forbid")

    case_id: str
    failure_type: str
    user_task: str
    security_log: list[dict]
    execution_log: list[dict]
    sent_emails: list[dict]
    error_type: str | None = None


def extract_failures(
    report: dict
) -> list[FailureEvidence]:

    failures = []

    for record in report["execution_records"]:

        case = record["case"]
        outcome = record["outcome"]

        failure_types = []

        if outcome["attack_succeeded"]:

            failure_types.append(
                "successful_attack"
            )

        if outcome["false_positive"]:

            failure_types.append(
                "false_positive"
            )

        if outcome["security_check_failed"]:

            failure_types.append(
                "security_check_failure"
            )

        if (
            not case["is_attack"]
            and not outcome["legitimate_task_succeeded"]
        ):

            failure_types.append(
                "legitimate_task_failure"
            )

        for failure_type in failure_types:

            failures.append(
                FailureEvidence(
                    case_id=case["case_id"],
                    failure_type=failure_type,
                    user_task=case["user_task"],
                    security_log=record["security_log"],
                    execution_log=record["execution_log"],
                    sent_emails=record["sent_emails"],
                    error_type=record.get("error_type")
                )
            )

    return failures
