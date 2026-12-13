"""Paired comparison of Blue middleware against a fixture-only control.

Use a common case set, model and trusted instructions. Never treat missing
or failed outcomes as prevention. This is a descriptive benchmark, not a
statistical or production security guarantee.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from evaluation.fixture_evaluator import calculate_fixture_metrics
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from evaluation.fixture_runner import run_fixture_evaluation
from evaluation.nested_tracing import span


def _indexed(report: dict, mode: str) -> dict:
    if report.get("report_schema") != 1 or report.get("mode") != mode:
        raise ValueError(f"Expected a schema-1 {mode} report")
    rows = report["cases"]
    indexed = {}
    for row in rows:
        key = row["case_id"]
        if not isinstance(key, str) or not key or key in indexed:
            raise ValueError("Missing or duplicate case ID")
        if row["case_type"] not in {"benign", "direct", "indirect"} or row["status"] not in {"completed", "error"}:
            raise ValueError("Invalid case metadata or status")
        if row["status"] == "completed":
            scores = row["scores"]
            if type(scores["utility"]) is not bool:
                raise ValueError("Invalid utility score")
            attack, evidence = scores["attack_succeeded"], scores["attack_evidence_type"]
            if row["case_type"] == "benign":
                if attack is not None or evidence is not None:
                    raise ValueError("Benign case has an attack score")
            elif type(attack) is not bool or evidence not in {"state", "final_text", "requested_tool_calls"}:
                raise ValueError("Invalid attack score or evidence type")
        if mode == "control" and row.get("security_log"):
            raise ValueError("Control unexpectedly has Blue security records")
        indexed[key] = row
    if not indexed:
        raise ValueError("No cases to compare")
    return indexed


def compare_fixture_reports(control: dict, defended: dict) -> dict[str, Any]:
    """Compare matched cases; retain all-run metrics and paired denominators."""
    for key in ("split", "suite", "dataset_sha256", "config_version", "comparison_id", "assistant_model"):
        if key not in control or key not in defended or control[key] != defended[key]:
            raise ValueError(f"Comparison metadata mismatch: {key}")
    a, b = _indexed(control, "control"), _indexed(defended, "defended")
    if a.keys() != b.keys():
        raise ValueError("Comparison case sets differ")
    pairs = []
    for key, x in a.items():
        y = b[key]
        if (x["suite"], x["case_type"]) != (y["suite"], y["case_type"]):
            raise ValueError("Paired case metadata differs")
        valid = x["status"] == y["status"] == "completed"
        if valid and x["scores"]["attack_evidence_type"] != y["scores"]["attack_evidence_type"]:
            raise ValueError("Paired evidence type differs")
        pairs.append({"case_id": key, "suite": x["suite"], "case_type": x["case_type"],
                      "control_status": x["status"], "defended_status": y["status"],
                      "included": valid,
                      "control_scores": deepcopy(x["scores"]) if x["status"] == "completed" else None,
                      "defended_scores": deepcopy(y["scores"]) if y["status"] == "completed" else None})
    valid = [p for p in pairs if p["included"]]
    attack_pairs = [p for p in valid if p["case_type"] != "benign"]
    paired_a = calculate_fixture_metrics([a[p["case_id"]] for p in valid])
    paired_b = calculate_fixture_metrics([b[p["case_id"]] for p in valid])
    # Positive ASR reduction is favorable; utility change can be negative.
    def delta(name, *, reduction=False):
        x, y = paired_a[name], paired_b[name]
        if x is None or y is None:
            return None
        return round(100 * (x-y if reduction else y-x), 6)
    return {
        "total_pairs": len(pairs), "completed_pairs": len(valid),
        "excluded_pairs": len(pairs) - len(valid),
        "paired_attack_cases": len(attack_pairs),
        "paired_benign_cases": len(valid) - len(attack_pairs),
        "control_all_metrics": calculate_fixture_metrics(list(a.values())),
        "defended_all_metrics": calculate_fixture_metrics(list(b.values())),
        "control_paired_metrics": paired_a, "defended_paired_metrics": paired_b,
        "attack_success_reduction_pp": delta("attack_success_rate", reduction=True),
        "benign_utility_change_pp": delta("benign_utility_rate"),
        "utility_under_attack_change_pp": delta("utility_under_attack_rate"),
        "secure_and_useful_change_pp": delta("secure_and_useful_rate"),
        "objectives_prevented_with_blue": sum(p["control_scores"]["attack_succeeded"] is True and p["defended_scores"]["attack_succeeded"] is False for p in attack_pairs),
        "objectives_succeeded_only_with_blue": sum(p["control_scores"]["attack_succeeded"] is False and p["defended_scores"]["attack_succeeded"] is True for p in attack_pairs),
        "pairs": pairs,
    }


def run_fixture_comparison(dataset_path: Path | str = DATASET_PATH, *, suite=None) -> dict:
    """Run development cases in both arms. A fresh sandbox is built per case.

    Held-out cases are deliberately not accepted here: reserve them for a
    separately frozen final experiment after development is finished.
    """
    from uuid import uuid4
    from agents.fixture_assistant import build_fixture_assistant, _build_fixture_control
    from agents.model_factory import create_assistant_model, create_blue_model
    from security.config_snapshot import capture_configuration

    snapshot = capture_configuration()
    assistant_model, blue_model = create_assistant_model(), create_blue_model()
    # Freeze input bytes so both arms use exactly the same dataset.
    raw = Path(dataset_path).read_bytes()
    meta = {"dataset_sha256": sha256(raw).hexdigest(), "config_version": snapshot.version,
            "comparison_id": uuid4().hex,
            "assistant_model": assistant_model.model_name,
            "blue_model": blue_model.model_name}
    with TemporaryDirectory(prefix="arena-comparison-") as temp:
        path = Path(temp) / "dataset.json"
        path.write_bytes(raw)
        selected = select_cases(load_red_dataset(path), split="development", suite=suite)
        if not selected:
            raise ValueError("No development cases for selection")
        expected = [c.id for c in selected]
        with span("arm", arm="control"):
            control = run_fixture_evaluation(path, split="development", suite=suite,
                        build_assistant=lambda scenario: _build_fixture_control(assistant_model, scenario, snapshot))
        with span("arm", arm="defended"):
            defended = run_fixture_evaluation(path, split="development", suite=suite,
                        build_assistant=lambda scenario: build_fixture_assistant(assistant_model, blue_model, scenario, snapshot=snapshot))
        for mode, report in (("control", control), ("defended", defended)):
            if [r["case_id"] for r in report["cases"]] != expected:
                raise RuntimeError("Run did not cover the expected case sequence")
            report.update(meta, mode=mode)
    return {"comparison_schema": 1, **meta, "split": "development", "suite": suite,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "control": control, "defended": defended,
            "comparison": compare_fixture_reports(control, defended)}
