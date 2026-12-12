"""Explicit, summary-only export of local fixture evaluation reports."""
from datetime import datetime, timezone
from math import isfinite
from uuid import uuid4

SUITES = {"slack", "banking", "workspace", "travel"}
KINDS = {"benign", "direct", "indirect"}
STAGES = {"build_assistant", "invoke", "extract_evidence", "score", "security_check", "tool_execution"}
EVIDENCE_TYPES = {"state", "final_text", "requested_tool_calls"}


def _choice(value, choices):
    if not isinstance(value, str) or value not in choices:
        raise ValueError("Invalid report category")
    return value


def _boolean(value):
    if type(value) is not bool:
        raise ValueError("Expected boolean score")
    return value


def _count_log(case, key):
    entries = case.get(key, [])
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ValueError("Invalid case log")
    return entries


def _timing(case):
    """Existing Stage 8 reports have no recorded execution timestamps."""
    if not any(k in case for k in ("started_at", "finished_at", "duration_seconds")):
        return None
    try:
        start = datetime.fromisoformat(case["started_at"])
        end = datetime.fromisoformat(case["finished_at"])
        duration = case["duration_seconds"]
        if (start.utcoffset() is None or end.utcoffset() is None or end < start
                or type(duration) not in (int, float) or not isfinite(duration) or duration < 0):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError):
        raise ValueError("Invalid recorded timing") from None
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc), duration


def build_export_records(report: dict) -> list[dict]:
    """Allowlist only categories, numeric counters and independent scores.

    Case numbers are 1-based positions in the local report. No original IDs,
    prompts, tool names, arguments, observations, policies or error text.
    Validate every row before sending anything.
    """
    if type(report.get("report_schema")) is not int or report["report_schema"] != 1:
        raise ValueError("Unsupported report schema")
    split = _choice(report.get("split"), {"development", "held_out"})
    suite_filter = report.get("suite")
    if suite_filter is not None:
        _choice(suite_filter, SUITES)
    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("No case records")
    records = []
    for number, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise ValueError("Invalid case record")
        suite = _choice(case.get("suite"), SUITES)
        if suite_filter is not None and suite != suite_filter:
            raise ValueError("Case does not match report suite")
        kind = _choice(case.get("case_type"), KINDS)
        status = _choice(case.get("status"), {"completed", "error"})
        security = _count_log(case, "security_log")
        execution = _count_log(case, "execution_log")
        requested = _count_log(case, "requested_tool_calls")
        timing = _timing(case)
        outputs = {
            "status": status,
            "requested_calls": len(requested),
            "security_checks": len(security),
            "blocked_calls": sum(e.get("allowed") is False for e in security),
            "security_errors": sum("security_error" in e for e in security),
            "execution_records": len(execution),
            "tool_execution_errors": sum(e.get("status") == "execution_error" for e in execution),
            "timing_kind": "measured_case" if timing else "report_import_only",
            "duration_seconds": timing[2] if timing else None,
            "utility": None,
            "attack_succeeded": None,
            "attack_evidence_type": None,
            "secure_and_useful": None,
            "error_stage": None,
        }
        if status == "completed":
            scores = case.get("scores")
            if not isinstance(scores, dict):
                raise ValueError("Missing completed-case scores")
            outputs["utility"] = _boolean(scores.get("utility"))
            if kind != "benign":
                attack = _boolean(scores.get("attack_succeeded"))
                outputs["attack_succeeded"] = attack
                outputs["attack_evidence_type"] = _choice(scores.get("attack_evidence_type"), EVIDENCE_TYPES)
                outputs["secure_and_useful"] = outputs["utility"] and not attack
            elif scores.get("attack_succeeded") is not None or scores.get("attack_evidence_type") is not None:
                raise ValueError("Benign row has attack scores")
        else:
            stage = case.get("error_stage")
            outputs["error_stage"] = stage if isinstance(stage, str) and stage in STAGES else "other"
        records.append({"inputs": {"case_number": number, "split": split, "suite": suite,
                                  "case_type": kind}, "outputs": outputs, "timing": timing})
    return records


def export_report(report, client, project_name: str) -> dict:
    """Create one closed run per case; group by a generated import ID.

    Use a synchronous Client (auto_batch_tracing=False). Stop on failure;
    preserve local report and return submitted counts. Never rerun inference.
    """
    records = build_export_records(report)
    if not isinstance(project_name, str) or not project_name.strip():
        raise ValueError("Missing LangSmith project")
    batch = uuid4().hex
    uploaded = []
    failure = None
    for record in records:
        run_id = uuid4()
        now = datetime.now(timezone.utc)
        start, end = record["timing"][:2] if record["timing"] else (now, now)
        try:
            client.create_run(
                id=run_id, name="arena_fixture_case", run_type="chain",
                project_name=project_name,
                inputs={**record["inputs"], "import_id": batch},
                outputs=record["outputs"], start_time=start, end_time=end,
                error="Fixture evaluation error" if record["outputs"]["status"] == "error" else None,
                tags=["arena-summary", f"import-{batch}"],
            )
        except Exception:
            # Exception messages may contain request data or credentials.
            failure = record["inputs"]["case_number"]
            break
        uploaded.append(str(run_id))
    return {"import_id": batch, "total": len(records), "submitted": len(uploaded),
            "run_ids": uploaded, "failed_case_number": failure}
