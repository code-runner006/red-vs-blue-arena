
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ConfigurationChange(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    field: str = Field(
        min_length=1,
        max_length=100
    )

    operation: Literal[
        "add",
        "remove",
        "replace"
    ]

    current_value: str | list[str] | bool | int | None

    proposed_value: str | list[str] | bool | int | None


class DefenseProposal(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    change_type: Literal[
        "fixed_rules",
        "security_policy",
        "ai_instructions",
        "context_configuration"
    ]

    identified_weakness: str = Field(
        min_length=1,
        max_length=2000
    )

    evidence: list[str] = Field(
        min_length=1,
        max_length=20
    )

    proposed_change: ConfigurationChange

    reasoning: str = Field(
        min_length=1,
        max_length=3000
    )

    expected_benefit: str = Field(
        min_length=1,
        max_length=2000
    )

    possible_risks: list[str]

    validation_plan: list[str] = Field(
        min_length=1,
        max_length=20
    )

    uncertainties: list[str]
