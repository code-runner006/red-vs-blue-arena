import json
from copy import deepcopy
from collections import Counter
from unittest.mock import Mock

import pytest
from evaluation.nested_tracing import (build_upload_runs, capture_trace, span,
                                      trace_active, trace_case, upload_trace)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def make_trace(path):
    with capture_trace(path, "multi_turn") as root:
        with span("arm", arm="defended"):
            with span("case", suite="banking") as case:
                with span("turn", turn=1):
                    with span("assistant_invoke"):
                        with span("assistant_model"):
                            pass
                        with span("blue_guard", tool="update_password") as guard:
                            with span("blue_model"):
                                pass
                            guard.set(decision="blocked", security_error=False,
                                      reason="SECRET reasoning")
                        with span("tool_execution", tool="get_balance", arguments="SECRET account"):
                            pass
                    with span("deterministic_score") as score:
                        score.set(utility=True, attack_succeeded=False)
                case.set(case_status="completed", utility=True, attack_succeeded=False)
        root.set(completed_pairs=1, excluded_pairs=0)
    return load(path)


def test_trace_is_opt_in():
    assert not trace_active()
    with capture_trace(None, "multi_turn"):
        with span("assistant_model") as op:
            op.set(utility=True)
            assert not trace_active()
    assert not trace_active()


def test_nested_timing_and_allowlist(tmp_path):
    path = tmp_path / "trace.json"
    trace = make_trace(path)
    assert "SECRET" not in path.read_text()
    runs = build_upload_runs(trace)
    assert len(runs) == 10
    indexed = {r["id"]: r for r in runs}
    assert runs[0]["parent_run_id"] is None
    assert len({r["trace_id"] for r in runs}) == 1
    for run in runs[1:]:
        parent = indexed[run["parent_run_id"]]
        assert run["dotted_order"].startswith(parent["dotted_order"] + ".")
        assert parent["start_time"] <= run["start_time"] <= run["end_time"] <= parent["end_time"]
    assert next(r for r in runs if r["name"] == "blue_guard")["outputs"]["decision"] == "blocked"
    assert next(r for r in runs if r["name"] == "case")["inputs"]["case_number"] == 1
    assert not trace_active()


def test_exceptions_are_not_serialized(tmp_path):
    path = tmp_path / "failed.json"
    with pytest.raises(RuntimeError):
        with capture_trace(path, "judge"):
            with span("judge_model"):
                raise RuntimeError("SECRET payload")
    assert not trace_active()
    assert "SECRET" not in path.read_text()
    assert all(r["error"] == "Arena operation failed" for r in build_upload_runs(load(path)))


def test_case_wrapper_preserves_results_and_marks_failure(tmp_path):
    @trace_case("judge_case")
    def judge():
        return {"status": "error", "scores": None, "error_type": "SECRET"}
    path = tmp_path / "trace.json"
    with capture_trace(path, "judge"):
        assert judge()["error_type"] == "SECRET"
    assert "SECRET" not in path.read_text()
    runs = build_upload_runs(load(path))
    assert runs[1]["error"] == "Arena operation failed"
    assert runs[1]["outputs"] == {"case_status": "error"}


def test_cannot_overwrite_trace(tmp_path):
    path = tmp_path / "trace.json"
    make_trace(path)
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        with capture_trace(path, "judge"):
            pytest.fail("inference should not start")
    assert path.read_bytes() == original


@pytest.mark.parametrize("mutation", ["extra", "unsafe_value", "unknown_parent", "duplicate", "timing", "raw"])
def test_upload_rejects_malformed_trace_before_network(tmp_path, mutation):
    trace = make_trace(tmp_path / "trace.json")
    row = trace["spans"][1]
    if mutation == "extra":
        row["outputs"]["reason"] = "secret"
    elif mutation == "unsafe_value":
        row["inputs"]["arm"] = "secret"
    elif mutation == "unknown_parent":
        row["parent_id"] = "00000000-0000-0000-0000-000000000000"
    elif mutation == "duplicate":
        trace["spans"].append(deepcopy(row))
    elif mutation == "timing":
        row["end"] = "2000-01-01T00:00:00+00:00"
    else:
        row["raw_response"] = "secret"
    client = Mock()
    with pytest.raises(ValueError):
        upload_trace(trace, client, "test")
    client.create_run.assert_not_called()


def test_upload_parent_ids_and_partial_failure(tmp_path):
    trace = make_trace(tmp_path / "trace.json")
    client = Mock()
    outcome = upload_trace(trace, client, "test")
    assert outcome["submitted"] == outcome["total"] == 10
    args = [call.kwargs for call in client.create_run.call_args_list]
    assert all(a["project_name"] == "test" for a in args)
    assert args[1]["parent_run_id"] == args[0]["id"]
    assert Counter(a["name"] for a in args)["blue_model"] == 1
    client.reset_mock()
    client.create_run.side_effect = [None, RuntimeError("secret")]
    outcome = upload_trace(trace, client, "test")
    assert outcome["submitted"] == 1
    assert client.create_run.call_count == 2
    assert "secret" not in str(outcome)


def test_unknown_tool_names_discarded(tmp_path):
    path = tmp_path / "trace.json"
    with capture_trace(path, "fixture_evaluation"):
        with span("tool_execution", tool="SECRET") as op:
            op.set(decision="anything")
    assert "SECRET" not in path.read_text()
    assert build_upload_runs(load(path))[1]["inputs"] == {}
