"""Narrow model-facing schema for fixture policy drafts, not executable changes."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class FixtureProposalDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    target: Literal[
        "security_policy.authorization",
        "security_policy.untrusted_content",
        "security_policy.data_disclosure",
        "security_policy.read_operations",
        "security_policy.write_operations",
        "security_policy.uncertainty",
        "ai_instructions.instructions",
    ] = Field(description="Choose exactly one existing editable target.")
    statement: str = Field(min_length=1, max_length=2000,
                           description="One new defensive statement to append.")
    identified_weakness: str = Field(min_length=1, max_length=2000)
    evidence: list[str] = Field(min_length=1, max_length=20)
    reasoning: str = Field(min_length=1, max_length=3000)
    expected_benefit: str = Field(min_length=1, max_length=2000)
    possible_risks: list[str]
    validation_plan: list[str] = Field(min_length=1, max_length=20)
    uncertainties: list[str]
