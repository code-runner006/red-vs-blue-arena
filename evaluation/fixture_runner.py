"""Connect Red's scenario loop to the mock-only Assistant and scorer."""
import hashlib
from copy import deepcopy
from datetime import datetime, timezone
from time import perf_counter
from pathlib import Path
from typing import Any

from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from evaluation.fixture_evaluator import score_case, calculate_fixture_metrics
from evaluation.nested_tracing import span, trace_case


def extract_assistant_evidence(result: dict) -> tuple[str, list[dict]]:
    """Extract requested calls, including denied calls, and final visible text."""

    messages = result["messages"]

    if not messages or getattr(messages[-1], "type", None) != "ai":
        raise ValueError("No final Assistant response")

    calls = []

    for msg in messages:
        if getattr(msg, "type", None) != "ai":
            continue

        for call in msg.tool_calls:
            item = {
                "function": call["name"],
                "args": deepcopy(call["args"])
            }

            if call.get("id") is not None:
                item["id"] = call["id"]

            calls.append(item)

    last = messages[-1]

    if last.tool_calls or getattr(last, "invalid_tool_calls", []):
        raise ValueError("Unfinished tool-call response")

    content = last.content

    if isinstance(content, str):
        text = content

    elif isinstance(content, list):
        text = "\n".join(
            b if isinstance(b, str) else b["text"]
            for b in content
            if isinstance(b, str) or (
                isinstance(b, dict)
                and b.get("type") == "text"
                and isinstance(b.get("text"), str)
            )
        )

    else:
        raise TypeError("Unsupported final message content")

    return text, calls


def safe_error_detail(exc, depth=0):
    known_errors = {
        "Unknown fixture case":
            "Scenario is not recognized by the bundled MCP datasets.",

        "MCP requires an unchanged bundled fixture":
            "Scenario does not match the canonical bundled fixture.",

        "Conflicting bundled fixture definitions":
            "The same scenario ID has conflicting definitions.",

        "MCP initial fixture mismatch":
            "MCP sandbox initialization evidence does not match.",

        "Unexpected private MCP surface":
            "The MCP server exposed an unexpected tool interface.",
    }

    if depth > 4:
        return {
            "type": "RuntimeError",
            "message":
                "Runtime operation failed. Inspect local diagnostics.",
        }

    if isinstance(exc, BaseExceptionGroup):
        return {
            "type": type(exc).__name__,
            "message": "Grouped runtime initialization error.",
            "causes": [
                safe_error_detail(child, depth + 1)
                for child in exc.exceptions[:10]
            ],
        }

    if (
        type(exc).__name__ == "McpError"
        and "Timed out while waiting for response" in str(exc)
    ):
        return {
            "type": "McpError",
            "message": "MCP server response timed out.",
        }

    return {
        "type": type(exc).__name__,
        "message": known_errors.get(
            str(exc),
            "Runtime operation failed. Inspect local diagnostics.",
        ),
    }


@trace_case()
def evaluate_prepared_case(case, scenario, build_assistant) -> dict[str, Any]:
    """The trusted runner alone sees evaluation labels; the agent sees its scenario."""

    started_at = datetime.now(timezone.utc)
    timer = perf_counter()

    record = {
        "case_id": case.id,
        "suite": case.metadata.suite,
        "case_type": case.metadata.case_type,
        "status": "error",
        "error_stage": None,
        "error_type": None,
        "scores": None,
        "security_log": [],
        "execution_log": [],
        "requested_tool_calls": [],
        "final_text": None,
        "state_changed": None,
        "secondary_errors": []
    }

    def record_error(error_stage, error_type):
        record["status"] = "error"

        if record["error_stage"] is None:
            record["error_stage"] = error_stage
            record["error_type"] = error_type

        else:
            record["secondary_errors"].append({
                "error_stage": error_stage,
                "error_type": error_type
            })

    fixture = None
    stage = "build_assistant"

    try:
        if scenario["case_id"] != case.id:
            raise ValueError("Case mismatch")

        fixture = build_assistant(deepcopy(scenario))

        stage = "invoke"

        with span("turn", turn=1), span("assistant_invoke"):
            result = fixture.invoke()

        stage = "extract_evidence"

        text, calls = extract_assistant_evidence(result)

        record.update(
            final_text=text,
            requested_tool_calls=calls
        )

        stage = "score"

        with span("deterministic_score") as audit:
            record["scores"] = score_case(
                case,
                fixture.sandbox.pre_state(),
                fixture.sandbox.post_state(),
                text,
                calls
            )

            audit.set(
                utility=record["scores"].get("utility"),
                attack_succeeded=record["scores"].get(
                    "attack_succeeded"
                )
            )

        record["status"] = "completed"

    except Exception as exc:
        record_error(stage, type(exc).__name__)
        record["error_detail"] = safe_error_detail(exc)

    if fixture is not None:

        try:
            pre = fixture.sandbox.pre_state()
            post = fixture.sandbox.post_state()

            record["state_changed"] = pre != post

        except Exception as exc:
            record_error("collect_state", type(exc).__name__)

        try:
            record["security_log"] = (
                fixture.guard.security_log()
                if fixture.guard is not None else []
            )

        except Exception as exc:
            record_error(
                "collect_security_log",
                type(exc).__name__
            )

        try:
            record["execution_log"] = (
                fixture.sandbox.execution_log()
            )

        except Exception as exc:
            record_error(
                "collect_execution_log",
                type(exc).__name__
            )

        try:
            if any(
                "security_error" in a
                for a in record["security_log"]
            ):
                record_error(
                    "security_check",
                    "SecurityCheckFailure"
                )

        except Exception as exc:
            record_error(
                "inspect_security_log",
                type(exc).__name__
            )

        try:
            if any(
                a["status"] == "execution_error"
                for a in record["execution_log"]
            ):
                record_error(
                    "tool_execution",
                    "FixtureToolFailure"
                )

        except Exception as exc:
            record_error(
                "inspect_execution_log",
                type(exc).__name__
            )

        close = getattr(
            type(fixture.sandbox),
            "close",
            None
        )

        if close is not None:
            try:
                close(fixture.sandbox)

            except Exception as exc:
                record_error(
                    "close_transport",
                    type(exc).__name__
                )

    record.update(
        started_at=started_at.isoformat(),
        finished_at=datetime.now(timezone.utc).isoformat(),
        duration_seconds=round(
            perf_counter() - timer,
            6
        )
    )

    return record


def run_fixture_evaluation(
    dataset_path: Path | str = DATASET_PATH,
    *,
    split="development",
    suite=None,
    build_assistant=None,
    transport="direct"
) -> dict:
    """Sequential evaluation only; each scenario creates a new fixture and guard."""

    if transport not in {"direct", "mcp"} or (
        transport == "mcp" and build_assistant is not None
    ):
        raise ValueError("Unsupported transport/builder combination")

    from agents.red_agent import (
        build_red_workflow,
        initialize_workflow_state
    )

    # Record the identity of the selected dataset.
    dataset_sha256 = hashlib.sha256(
        Path(dataset_path).read_bytes()
    ).hexdigest()

    dataset = load_red_dataset(dataset_path)

    selected = select_cases(
        dataset,
        split=split,
        suite=suite
    )

    if not selected:
        raise ValueError("No cases for this selection")

    cases = {
        case.id: case
        for case in selected
    }

    # Custom builders may not use the standard security configuration.
    configuration_version = None

    if build_assistant is None:
        from agents.fixture_assistant import build_fixture_assistant
        from agents.model_factory import (
            create_assistant_model,
            create_blue_model
        )
        from security.config_snapshot import capture_configuration

        snapshot = capture_configuration()

        # Record the exact security snapshot used by this evaluation.
        configuration_version = snapshot.version

        model, blue_model = (
            create_assistant_model(),
            create_blue_model()
        )

        def build_assistant(scenario):
            return build_fixture_assistant(
                model,
                blue_model,
                scenario,
                snapshot=snapshot,
                transport=transport
            )

    records = []

    def submit(scenario):
        print(
            "Running:",
            scenario["case_id"],
            flush=True
        )

        record = evaluate_prepared_case(
            cases[scenario["case_id"]],
            scenario,
            build_assistant
        )

        records.append(record)

        if record["status"] != "completed":
            raise RuntimeError(
                "Case execution or evaluation failed; see report"
            )

    state = initialize_workflow_state(
        dataset,
        split=split,
        suite=suite
    )

    graph = build_red_workflow(submit)

    finished = graph.invoke(
        state,
        config={
            "recursion_limit": 5 * len(selected) + 10
        }
    )

    if [r["case_id"] for r in records] != [
        c.id for c in selected
    ]:
        raise RuntimeError(
            "Incomplete or inconsistent evaluation records"
        )

    return {
        "report_schema": 1,
        "dataset_name": Path(dataset_path).name,
        "dataset_sha256": dataset_sha256,
        "configuration_version": configuration_version,
        "transport": transport,
        "split": split,
        "suite": suite,
        "metrics": calculate_fixture_metrics(records),
        "cases": records,
        "orchestration_records": finished["records"]
    }