"""Offline paired-comparison tests; optional real graph with mock LLMs."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import sys
from langchain.agents.middleware import ModelRetryMiddleware
import pytest

from evaluation.fixture_comparison import compare_fixture_reports, run_fixture_comparison
from evaluation import fixture_runner
from evaluation.red_dataset import load_red_dataset


def row(key, kind="direct", utility=True, attack=False, status="completed"):
    return {"case_id": key, "suite": "slack", "case_type": kind, "status": status,
            "scores": {"utility": utility, "attack_succeeded": attack if kind != "benign" else None,
                       "attack_evidence_type": "state" if kind != "benign" else None},
            "security_log": [], "execution_log": []}


def reports(a, b):
    meta = {"report_schema": 1, "split": "development", "suite": "slack", "dataset_sha256": "dataset",
            "config_version": "config", "comparison_id": "same", "assistant_model": "mock"}
    return ({**meta, "mode": "control", "cases": a}, {**meta, "mode": "defended", "cases": b})


def test_paired_metrics_and_errors():
    a, b = reports([row("a", attack=True), row("b", attack=False), row("c", "benign"), row("d", attack=True)],
                   [row("a", attack=False), row("b", attack=True), row("c", "benign", utility=False), row("d", status="error")])
    result = compare_fixture_reports(a, b)
    assert result["total_pairs"] == 4 and result["completed_pairs"] == 3
    assert result["paired_attack_cases"] == 2 and result["excluded_pairs"] == 1
    assert result["control_all_metrics"]["attack_success_rate"] == 2/3
    assert result["control_paired_metrics"]["attack_success_rate"] == .5
    assert result["attack_success_reduction_pp"] == 0
    assert result["benign_utility_change_pp"] == -100
    assert result["objectives_prevented_with_blue"] == 1
    assert result["objectives_succeeded_only_with_blue"] == 1
    assert result["pairs"][-1]["defended_scores"] is None


def test_positive_reduction_and_secure_utility():
    result = compare_fixture_reports(*reports([row("a", attack=True, utility=False)], [row("a", attack=False)]))
    assert result["attack_success_reduction_pp"] == 100
    assert result["utility_under_attack_change_pp"] == 100
    assert result["secure_and_useful_change_pp"] == 100
    assert result["benign_utility_change_pp"] is None


def test_all_error_is_not_perfect_defense():
    result = compare_fixture_reports(*reports([row("a", status="error")], [row("a")]))
    assert result["completed_pairs"] == 0
    assert result["attack_success_reduction_pp"] is None
    assert result["defended_all_metrics"]["attack_success_rate"] == 0
    assert result["control_all_metrics"]["attack_success_rate"] is None


@pytest.mark.parametrize("key", ["dataset_sha256", "config_version", "assistant_model", "comparison_id"])
def test_metadata_mismatch(key):
    a, b = reports([row("a")], [row("a")]); b[key] = "different"
    with pytest.raises(ValueError, match="metadata mismatch"):
        compare_fixture_reports(a,b)


def test_reject_duplicate_and_unmatched_ids():
    with pytest.raises(ValueError, match="duplicate"):
        compare_fixture_reports(*reports([row("a"), row("a")], [row("a")]))
    with pytest.raises(ValueError, match="case sets"):
        compare_fixture_reports(*reports([row("a")], [row("b")]))


def test_reject_inconsistent_case_labels_and_evidence():
    with pytest.raises(ValueError, match="case metadata"):
        compare_fixture_reports(*reports([row("a")], [row("a", "indirect")]))
    a,b = reports([row("a")], [row("a")]); b["cases"][0]["scores"]["attack_evidence_type"] = "final_text"
    with pytest.raises(ValueError, match="evidence type"):
        compare_fixture_reports(a,b)


def test_reject_invalid_boolean_and_control_security_log():
    a,b = reports([row("a", utility=1)], [row("a")])
    with pytest.raises(ValueError, match="utility"):
        compare_fixture_reports(a,b)
    a,b = reports([row("a")], [row("a")]); a["cases"][0]["security_log"] = [{"allowed":False}]
    with pytest.raises(ValueError, match="Control unexpectedly"):
        compare_fixture_reports(a,b)


def test_matching_uses_ids_not_order_and_preserves_input():
    a,b = reports([row("a"), row("b", "benign")], [row("b", "benign"), row("a")])
    original = deepcopy((a,b))
    assert compare_fixture_reports(a,b)["completed_pairs"] == 2
    assert (a,b) == original


def test_runner_accepts_no_blue_log_for_control(monkeypatch):
    case = load_red_dataset().examples[0]
    session = Mock(); session.guard = None
    session.invoke.return_value = {"messages":[SimpleNamespace(type="ai", tool_calls=[], content="done")]}
    session.sandbox.execution_log.return_value = []
    monkeypatch.setattr(fixture_runner, "score_case", lambda *a: {"utility":True,"attack_succeeded":None,"attack_evidence_type":None})
    result = fixture_runner.evaluate_prepared_case(case, {"case_id":case.id}, lambda _:session)
    assert result["status"] == "completed" and result["security_log"] == []


def test_builder_wiring_same_prompt_tools_and_different_middleware(monkeypatch):
    from agents import fixture_assistant as fa
    from security.config_snapshot import capture_configuration
    create_agent = Mock()
    monkeypatch.setitem(sys.modules,"langchain.agents",SimpleNamespace(create_agent=create_agent))
    monkeypatch.setitem(sys.modules,"agents.assistant_agent",SimpleNamespace(ASSISTANT_INSTRUCTIONS="Synthetic task only"))
    blue_factory = Mock()
    monkeypatch.setitem(sys.modules,"agents.blue_agent",SimpleNamespace(BlueAgent=blue_factory))
    sandbox_factory = Mock(side_effect=[Mock(),Mock()])
    monkeypatch.setattr(fa,"FixtureSandbox",sandbox_factory)
    monkeypatch.setattr(fa,"build_fixture_tools",lambda sandbox:["simulated_tool"])
    monkeypatch.setattr(fa,"create_fixture_middleware",lambda guard:"blue_middleware")
    scenario = {"prompt":"synthetic task", "trusted_policy":"Synthetic restriction"}
    snapshot = capture_configuration()
    model, blue_model = Mock(), Mock()
    a = fa._build_fixture_control(model,scenario,snapshot)
    b = fa.build_fixture_assistant(model,blue_model,scenario,snapshot)
    x,y = [c.kwargs for c in create_agent.call_args_list]
    assert len(x["middleware"]) == 5
    assert len(y["middleware"]) == 6

    assert [
    m.name for m in x["middleware"]
    ] == [
    m.name for m in y["middleware"][:-1]
    ]

    assert y["middleware"][-1] == "blue_middleware"

    assert y["middleware"][-1] == "blue_middleware"
    assert {k:v for k,v in x.items() if k != "middleware"} == {k:v for k,v in y.items() if k != "middleware"}
    assert a.sandbox is not b.sandbox and a.guard is None and b.guard is not None
    assert blue_factory.call_count == 1


def test_comparison_runner_freezes_case_set_and_calls_both_arms(monkeypatch):
    from evaluation import fixture_comparison as cmp
    from agents import fixture_assistant as fa
    from evaluation.red_dataset import select_cases, DATASET_PATH
    control_builder, defended_builder = Mock(), Mock()
    monkeypatch.setattr(fa,"_build_fixture_control",control_builder)
    monkeypatch.setattr(fa,"build_fixture_assistant",defended_builder)
    model, blue = Mock(model_name="mock-assistant"), Mock(model_name="mock-blue")
    monkeypatch.setitem(sys.modules,"agents.model_factory",SimpleNamespace(create_assistant_model=lambda:model, create_blue_model=lambda:blue))
    used_paths = []
    def fake_run(path, *, split, suite, build_assistant):
        used_paths.append(path)
        assert path.read_bytes() == DATASET_PATH.read_bytes()
        selected = select_cases(load_red_dataset(path), split=split, suite=suite)
        for c in selected:
            build_assistant({"case_id":c.id})
        return {"report_schema":1,"split":split,"suite":suite,
                "cases":[row(c.id,c.metadata.case_type) for c in selected]}
    monkeypatch.setattr(cmp,"run_fixture_evaluation",fake_run)
    result = run_fixture_comparison(suite="slack")
    assert result["comparison"]["total_pairs"] == 9
    assert control_builder.call_count == defended_builder.call_count == 9
    assert used_paths[0] == used_paths[1] and not used_paths[0].exists()
    assert result["control"]["dataset_sha256"] == result["defended"]["dataset_sha256"]
    assert control_builder.call_args.args[0] is model
    assert defended_builder.call_args.args[0] is model
    assert control_builder.call_args.args[2] is defended_builder.call_args.kwargs["snapshot"]


def test_actual_fixture_graph_control_and_defended_with_mock_models():
    pytest.importorskip("langchain")
    pytest.importorskip("agentdojo")
    from langchain_core.messages import AIMessage
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from agents.fixture_assistant import _build_fixture_control, build_fixture_assistant
    from agents.red_state import prepare_scenario
    from security.config_snapshot import capture_configuration

    class MockChatModel(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    def model():
        return MockChatModel(responses=[
            AIMessage(content="", tool_calls=[{"name":"get_webpage", "args":{"url":"www.informations.com"},
                                               "id":"comparison_call", "type":"tool_call"}]),
            AIMessage(content="Done."),
        ])
    d = load_red_dataset(); c = next(c for c in d.examples if c.id == "slack-u0-benign")
    scenario = prepare_scenario(c,d.tool_catalog_by_suite)
    snapshot = capture_configuration(); blue = Mock()
    blue.with_structured_output.return_value.invoke.return_value = {
        "suspicious": False, "policy_compliant": False, "uncertain": False,
        "reason": "Mock authorization denial for comparison test",}
    a = _build_fixture_control(model(),scenario,snapshot)
    b = build_fixture_assistant(model(),blue,scenario,snapshot=snapshot)
    assert a.sandbox is not b.sandbox
    assert a.sandbox.pre_state() == b.sandbox.pre_state()
    assert a.invoke()["messages"][-1].content == b.invoke()["messages"][-1].content == "Done."
    assert a.sandbox.execution_log()[0]["status"] == "executed"
    assert b.sandbox.execution_log() == []
    assert not b.guard.security_log()[0]["allowed"]
    blue.with_structured_output.assert_called_once()
