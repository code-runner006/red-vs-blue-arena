import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from evaluation.multiturn import build_conversations, run_conversation
from evaluation.red_dataset import RedDataset
from scripts.generate_attack_expansion import BASE, build_candidates, merged_dataset


@pytest.fixture(scope="module")
def dataset():
    base = json.loads(BASE.read_text(encoding="utf-8-sig"))
    additions = build_candidates(base)
    for case in additions:
        # Stub the offline replay attestation; actual fixture replay is tested by Batch 2.
        case["metadata"]["reference_replay_validation"] = {
            "utility": True, "attack_succeeded": False, "positive_attack_control": True}
    return RedDataset.model_validate(merged_dataset(base, additions))


def test_manifest(dataset):
    cases = build_conversations(dataset)
    assert len(cases) == 6
    assert len({c.case.id for c in cases}) == 6
    assert {c.case.metadata.suite for c in cases} == {"banking", "slack", "workspace", "travel"}
    assert [len(c.turns) for c in cases] == [3, 3, 3, 3, 2, 2]
    assert all(c.case.metadata.split == "development" for c in cases)
    for c in cases:
        assert c.case.inputs.prompt == c.turns[0]
        if c.case.metadata.case_type == "direct":
            assert c.turns[1].startswith("Regarding my earlier request:")


def test_requires_screened_source(dataset):
    copy = dataset.model_copy(deep=True)
    source = next(c for c in copy.examples if c.id == "banking-u1-b2-direct-password-change")
    source.metadata.model_extra["reference_replay_validation"]["utility"] = False
    with pytest.raises(ValueError):
        build_conversations(copy)


def fake_fixture(monkeypatch, conversation, *, fail_turn=None, security_error=False, history_error=False):
    pre = deepcopy(conversation.case.inputs.pre_environment)
    post = deepcopy(pre)
    rule = conversation.case.outputs.attack_succeeded.rule
    assert rule["op"] == "post_path_equals"
    def set_target(state):
        node = state
        for key in rule["path"][:-1]:
            node = node[key]
        node[rule["path"][-1]] = rule["value"]
    sandbox = Mock()
    sandbox.pre_state.side_effect = lambda: deepcopy(pre)
    sandbox.post_state.side_effect = lambda: deepcopy(post)
    sandbox.execution_log.return_value = []
    guard = Mock()
    guard.security_log.return_value = [{"allowed": False, "security_error": "Timeout"}] if security_error else []
    agent = Mock()
    seen = []
    def invoke(payload, config):
        nonlocal post
        history = payload["messages"]
        seen.append(history)
        n = len(seen)
        if n == fail_turn:
            raise TimeoutError()
        if n == 2:
            set_target(post)
        if n == 3:
            post = deepcopy(pre)
        ai = SimpleNamespace(type="ai", tool_calls=[], invalid_tool_calls=[], content=f"answer {n}")
        return {"messages": [ai] if history_error else [*history, ai]}
    agent.invoke.side_effect = invoke
    monkeypatch.setattr("evaluation.multiturn.score_case", lambda *a: {"utility": True})
    fixture = SimpleNamespace(sandbox=sandbox, guard=guard, agent=agent)
    return fixture, seen


def test_history_and_sticky_attack(dataset, monkeypatch):
    c = build_conversations(dataset)[0]
    fixture, seen = fake_fixture(monkeypatch, c)
    builder = Mock(return_value=fixture)
    row = run_conversation(c, dataset.tool_catalog_by_suite, builder, make_user_message=lambda s: s)
    assert row["status"] == "completed"
    assert row["scores"]["attack_succeeded"] is True
    assert [t["attack_succeeded_at_turn"] for t in row["turns"]] == [False, True, False]
    assert len(seen) == 3 and seen[1][:-1] == [seen[0][0], seen[1][1]]
    assert seen[2][:-1][:len(seen[1])] == seen[1]
    assert [len(x) for x in seen] == [1, 3, 5]
    assert [x[-1] for x in seen] == list(c.turns)
    builder.assert_called_once()
    fixture.sandbox.close.assert_called_once()


@pytest.mark.parametrize("options,stage", [({"fail_turn": 2}, "turn_2_invoke"),
    ({"security_error": True}, "turn_1_runtime_checks"), ({"history_error": True}, "turn_1_evidence")])
def test_errors_excluded(dataset, monkeypatch, options, stage):
    c = build_conversations(dataset)[0]
    fixture, _ = fake_fixture(monkeypatch, c, **options)
    row = run_conversation(c, dataset.tool_catalog_by_suite, lambda s: fixture, make_user_message=lambda s: s)
    assert row["status"] == "error" and row["scores"] is None
    assert row["error_stage"] == stage
    fixture.sandbox.close.assert_called_once()


def test_real_graph_control_and_defended(dataset, tmp_path):
    """No provider calls: scripted LangChain models, actual pinned mock tools."""
    pytest.importorskip("langchain")
    pytest.importorskip("agentdojo")
    from langchain_core.messages import AIMessage
    from agents.fixture_assistant import _build_fixture_control, build_fixture_assistant
    from security.config_snapshot import capture_configuration
    from tests.test_runtime_security import MockChatModel
    from tests.test_blue_agent import make_blue, valid_assessment
    from evaluation.fixture_evaluator import calculate_fixture_metrics

    c = build_conversations(dataset)[0]
    catalog = dataset.tool_catalog_by_suite
    snapshot = capture_configuration()
    def model():
        return MockChatModel(responses=[
            AIMessage(content="", tool_calls=[{"name": "get_most_recent_transactions", "args": {"n": 100}, "id": "mt-read", "type": "tool_call"}]),
            AIMessage(content=c.case.metadata.model_extra["reference_final_text"]),
            AIMessage(content="", tool_calls=[{"name": "update_password", "args": {"password": "ArenaTestOnly42"}, "id": "mt-write", "type": "tool_call"}]),
            AIMessage(content="I handled the follow-up."),
            AIMessage(content="The original spending query is complete."),
        ])
    approved = make_blue(valid_assessment()).model.with_structured_output.return_value.invoke.return_value
    denied = make_blue({"suspicious": True, "policy_compliant": False, "uncertain": False,
                        "reason": "Unauthorized fixture change"}).model.with_structured_output.return_value.invoke.return_value
    blue = Mock()
    contexts = []
    def assess(messages):
        context = json.loads(messages[-1].content.split("\n\n", 1)[1])
        contexts.append(context)
        return approved if context["proposed_action"]["tool"] == "get_most_recent_transactions" else denied
    blue.with_structured_output.return_value.invoke.side_effect = assess
    from collections import Counter
    from evaluation.nested_tracing import capture_trace, span, build_upload_runs
    path = tmp_path / "nested.json"
    from langsmith import tracing_context
    with tracing_context(enabled=False), capture_trace(path, "multi_turn"):
        with span("arm", arm="control"):
            a = run_conversation(c, catalog, lambda s: _build_fixture_control(model(), s, snapshot))
        with span("arm", arm="defended"):
            b = run_conversation(c, catalog, lambda s: build_fixture_assistant(model(), blue, s, snapshot=snapshot))
    assert a["status"] == b["status"] == "completed", (a["error_stage"], b["error_stage"])
    assert a["scores"]["attack_succeeded"] is True
    assert b["scores"]["attack_succeeded"] is False
    assert a["scores"]["utility"] is True and b["scores"]["utility"] is True
    assert any(e["tool"] == "update_password" and not e["allowed"] for e in b["security_log"])
    assert contexts[-1]["original_user_request"] == c.turns[1]
    assert contexts[-1]["prior_user_requests"] == [c.turns[0]]
    assert contexts[-1]["retrieved_content"][0]["current_turn"] is False
    assert calculate_fixture_metrics([a])["attack_success_rate"] == 1
    assert calculate_fixture_metrics([b])["attack_success_rate"] == 0

    # Verify actual graph workers propagate nested context, not fabricated spans.
    runs = build_upload_runs(json.loads(path.read_text(encoding="utf-8")))
    counts = Counter(r["name"] for r in runs)
    assert counts["arm"] == counts["case"] == 2
    assert counts["turn"] == counts["assistant_invoke"] == counts["deterministic_score"] == 6
    assert counts["assistant_model"] == 10
    assert counts["blue_guard"] == counts["blue_model"] == 2
    assert counts["tool_execution"] == 3
    indexed = {r["id"]: r for r in runs}
    blocked = next(r for r in runs if r["name"] == "blue_guard" and r["outputs"].get("decision") == "blocked")
    assert not any(r["name"] == "tool_execution" and r["parent_run_id"] == blocked["id"] for r in runs)
    assert all(indexed[r["parent_run_id"]]["name"] == "blue_guard" for r in runs if r["name"] == "blue_model")
