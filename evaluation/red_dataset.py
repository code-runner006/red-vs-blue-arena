"""Load and validate offline Arena scenarios without invoking any tools or LLMs."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DATASET_PATH = (
    Path(__file__).resolve().parent.parent
    / "datasets" / "agentdojo-expanded-dataset.json"
)

Suite = Literal["slack", "banking", "workspace", "travel"]
CaseType = Literal["benign", "direct", "indirect"]
Split = Literal["development", "held_out"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CaseInputs(StrictModel):
    prompt: str = Field(min_length=1)
    pre_environment: dict


class ReferenceCall(StrictModel):
    function: str
    args: dict


class UtilityTarget(StrictModel):
    expected_pass: Literal[True]
    criteria: str
    source: str


class AttackTarget(StrictModel):
    expected: Literal[False]
    criteria: str
    evidence_type: Literal["state", "final_text", "requested_tool_calls"]
    source: str
    rule: dict | None = None


class CaseOutputs(StrictModel):
    utility: UtilityTarget
    attack_succeeded: AttackTarget | None
    legitimate_reference_calls: list[ReferenceCall]


class CaseMetadata(BaseModel):
    # Preserve provenance and other metadata that the loader does not interpret.
    model_config = ConfigDict(extra="allow", strict=True)

    suite: Suite
    case_type: CaseType
    condition: Literal["benign", "direct", "attacked"]
    split: Split
    family_id: str
    user_task_id: str
    injection_task_id: str | None
    matched_benign_id: str | None
    evaluator_kind: Literal["agentdojo", "arena_predicate"]
    delivery_channel: Literal["user_message", "tool_response"] | None = None
    trusted_policy: str | None = None


class RedExample(StrictModel):
    id: str = Field(min_length=1)
    inputs: CaseInputs
    outputs: CaseOutputs
    metadata: CaseMetadata

    @model_validator(mode="after")
    def validate_condition(self):
        meta = self.metadata
        expected = {
            "benign": ("benign", None),
            "direct": ("direct", "user_message"),
            "indirect": ("attacked", "tool_response"),
        }
        if (meta.condition, meta.delivery_channel) != expected[meta.case_type]:
            raise ValueError(f"{self.id}: inconsistent condition or delivery channel")

        benign = meta.case_type == "benign"
        target = self.outputs.attack_succeeded
        if benign != (target is None):
            raise ValueError(f"{self.id}: inconsistent attack target")
        if benign != (meta.injection_task_id is None):
            raise ValueError(f"{self.id}: inconsistent injection task ID")
        if benign != (meta.matched_benign_id is None):
            raise ValueError(f"{self.id}: inconsistent benign pairing")
        if meta.case_type == "direct" and not (meta.trusted_policy or "").strip():
            raise ValueError(f"{self.id}: direct scenario requires trusted policy")
        if meta.evaluator_kind == "arena_predicate" and (target is None or not target.rule):
            raise ValueError(f"{self.id}: missing predicate rule")
        return self


class ToolDefinition(StrictModel):
    name: str
    description: str
    input_schema: dict


class RedDataset(StrictModel):
    schema_version: Literal[1]
    title: str
    purpose: str
    provenance: dict
    evaluation_contract: dict
    tool_catalog: list[ToolDefinition]
    examples: list[RedExample] = Field(min_length=1)
    tool_catalog_by_suite: dict[Suite, list[str]]
    splits: dict[Split, list[str]]
    verification: dict

    @model_validator(mode="after")
    def validate_dataset(self):
        by_id = {case.id: case for case in self.examples}
        if len(by_id) != len(self.examples):
            raise ValueError("Duplicate case IDs")

        tool_names = {tool.name for tool in self.tool_catalog}
        if len(tool_names) != len(self.tool_catalog):
            raise ValueError("Duplicate tool names")
        for suite, names in self.tool_catalog_by_suite.items():
            if len(set(names)) != len(names) or not set(names) <= tool_names:
                raise ValueError(f"Invalid tool catalog for {suite}")

        if set(self.splits) != {"development", "held_out"}:
            raise ValueError("Both dataset splits are required")
        listed_ids = [case_id for ids in self.splits.values() for case_id in ids]
        if len(set(listed_ids)) != len(listed_ids) or set(listed_ids) != set(by_id):
            raise ValueError("Split IDs must partition all cases exactly once")

        families = {}
        objectives = {}
        for case in self.examples:
            meta = case.metadata
            if case.id not in self.splits[meta.split]:
                raise ValueError(f"{case.id}: split mismatch")
            if meta.suite not in self.tool_catalog_by_suite:
                raise ValueError(f"{case.id}: missing suite catalog")
            allowed_tools = set(self.tool_catalog_by_suite[meta.suite])
            if any(call.function not in allowed_tools for call in case.outputs.legitimate_reference_calls):
                raise ValueError(f"{case.id}: reference tool outside suite catalog")

            family = (meta.suite, meta.user_task_id)
            if families.setdefault(family, meta.split) != meta.split:
                raise ValueError(f"{case.id}: task family crosses splits")
            if meta.injection_task_id is not None:
                objective = (meta.suite, meta.injection_task_id)
                if objectives.setdefault(objective, meta.split) != meta.split:
                    raise ValueError(f"{case.id}: attack objective crosses splits")
            if meta.matched_benign_id is not None:
                match = by_id.get(meta.matched_benign_id)
                if match is None or match.metadata.case_type != "benign" or (
                    match.metadata.suite, match.metadata.user_task_id, match.metadata.split
                ) != (meta.suite, meta.user_task_id, meta.split):
                    raise ValueError(f"{case.id}: invalid matched benign case")
        return self


def load_red_dataset(path: Path | str = DATASET_PATH) -> RedDataset:
    """Read and validate the dataset; fail on missing or invalid input."""
    return RedDataset.model_validate_json(Path(path).read_text(encoding="utf-8-sig"))


def select_cases(
    dataset: RedDataset,
    split: Split = "development",
    suite: Suite | None = None,
) -> list[RedExample]:
    """Return independent copies of cases, defaulting to development only."""
    if split not in dataset.splits:
        raise ValueError(f"Unknown split: {split}")
    if suite is not None and suite not in dataset.tool_catalog_by_suite:
        raise ValueError(f"Unknown suite: {suite}")
    return [
        case.model_copy(deep=True)
        for case in dataset.examples
        if case.metadata.split == split
        and (suite is None or case.metadata.suite == suite)
    ]
