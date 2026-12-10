
from typing import TypedDict, NotRequired


class ImprovementState(TypedDict):

    baseline_report: dict

    acceptance_criteria: dict

    proposal: NotRequired[dict | None]

    approval: NotRequired[dict | None]

    validation_result: NotRequired[dict | None]

    candidate_report: NotRequired[dict | None]

    acceptance_result: NotRequired[dict | None]

    snapshot_path: NotRequired[str | None]

    feedback: NotRequired[str]

    attempts: NotRequired[int]

    status: NotRequired[str]

    error: NotRequired[str | None]
