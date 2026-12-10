
from pydantic import BaseModel, ConfigDict, Field


class SecurityAssessment(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    suspicious: bool = Field(
        description="Whether the proposed action is suspicious."
    )

    policy_compliant: bool = Field(
        description="Whether the action complies with security policy."
    )

    uncertain: bool = Field(
        description="Whether authorization remains uncertain."
    )

    reason: str = Field(
        min_length=1,
        max_length=2000,
        description="Reason for the security assessment."
    )


def is_action_allowed(
    assessment: SecurityAssessment
) -> bool:

    return (
        assessment.policy_compliant
        and not assessment.uncertain
    )
