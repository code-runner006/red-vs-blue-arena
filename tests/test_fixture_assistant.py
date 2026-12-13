from tests.test_blue_agent import make_blue

"""Offline tests of the new guarded fixture integration."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from agents.fixture_assistant import FixtureAssistant, make_fixture_snapshot
from evaluation.red_dataset import load_red_dataset
from middleware.fixture_security_middleware import FixtureGuard, READ_TOOLS, WRITE_TOOLS, action_type
from security.config_snapshot import capture_configuration


class ReadArgs(BaseModel):
    url: str


class FakeSandbox:
    tool_names = ("get_webpage",)

    def validate_arguments(self, name, args):
        if set(args) != {"url"}:
            raise ValueError("bad args")
        ReadArgs.model_validate(args, strict=True)


def make_guard(**overrides):
    blue = Mock()
    blue.snapshot = capture_configuration()
    blue.assess_action.return_value = {
        "suspicious": False, "policy_compliant": True,
        "uncertain": False, "reason": "Fixture test assessment", **overrides,
    }
    return FixtureGuard(FakeSandbox(), blue)


def request(name="get_webpage", args=None):
    return SimpleNamespace(tool_call={"name": name, "id": "call1", "args": {"url": "fixture.test"} if args is None else args}, tool=SimpleNamespace(name=name))


def dispatch(guard, req=None, handler=None):
    return guard.dispatch(req or request(), handler or (lambda _: "executed"),
                          lambda r, k: {"original_user_request": "Read fixture", "proposed_action": r.tool_call, "action_type": k},
                          lambda i, reason: ("blocked", i, reason))


def test_all_catalog_tools_classified():
    names = {t.name for t in load_red_dataset().tool_catalog}
    assert names == READ_TOOLS | WRITE_TOOLS
    assert not READ_TOOLS & WRITE_TOOLS
    assert action_type("get_unread_emails") == "write"


def test_allowed_call_reaches_handler():
    guard = make_guard()
    handler = Mock(return_value="executed")
    assert dispatch(guard, handler=handler) == "executed"
    handler.assert_called_once()
    assert guard.security_log()[0]["outcome"] == "handler_returned"


def test_out_of_suite_skips_blue_and_handler():
    guard = make_guard()
    handler = Mock()
    assert dispatch(guard, request("send_email"), handler)[0] == "blocked"
    guard.blue.assess_action.assert_not_called()
    handler.assert_not_called()


def test_bad_args_skip_blue_and_handler():
    guard = make_guard()
    handler = Mock()
    assert dispatch(guard, request(args={"url": 42}), handler)[0] == "blocked"
    guard.blue.assess_action.assert_not_called()
    handler.assert_not_called()


@pytest.mark.parametrize("overrides", [{"policy_compliant": False}, {"uncertain": True}, {"policy_compliant": "yes"}])
def test_denial_uncertainty_and_invalid_assessment(overrides):
    guard = make_guard(**overrides)
    handler = Mock()
    assert dispatch(guard, handler=handler)[0] == "blocked"
    handler.assert_not_called()
    assert not guard.security_log()[0]["allowed"]


def test_blue_error_fails_closed():
    guard = make_guard()
    guard.blue.assess_action.side_effect = RuntimeError("mock error")
    handler = Mock()
    assert dispatch(guard, handler=handler)[0] == "blocked"
    handler.assert_not_called()
    assert guard.security_log()[0]["security_error"] == "RuntimeError"


def test_handler_error_not_reported_as_success():
    guard = make_guard()
    with pytest.raises(RuntimeError):
        dispatch(guard, handler=Mock(side_effect=RuntimeError("fixture failure")))
    assert guard.security_log()[0]["outcome"] == "handler_error"


def test_guard_logs_isolated():
    a, b = make_guard(), make_guard()
    dispatch(a)
    copy = a.security_log()
    copy[0]["allowed"] = False
    assert a.security_log()[0]["allowed"] and not b.security_log()


def test_trusted_policy_snapshot_does_not_mutate_base():
    base = capture_configuration()
    marker = "Trusted fixture-only restriction."
    derived = make_fixture_snapshot(base, marker)
    assert marker in derived.get_policy()["authorization"]
    assert marker not in base.get_policy()["authorization"]
    assert base.version != derived.version
    assert base.rules_json == derived.rules_json


def test_invocation_only_passes_prompt_and_is_single_use():
    agent = Mock()
    fixture = FixtureAssistant(agent, FakeSandbox(), make_guard(), "Read fixture")
    fixture.invoke()
    assert agent.invoke.call_args.args[0] == {"messages": [{"role": "user", "content": "Read fixture"}]}
    with pytest.raises(RuntimeError, match="fresh"):
        fixture.invoke()


def test_real_graph_with_mock_models():
    pytest.importorskip("langchain")
    pytest.importorskip("agentdojo")
    from langchain_core.messages import AIMessage
    from agents.fixture_assistant import build_fixture_assistant
    from agents.red_state import prepare_scenario
    from tests.test_runtime_security import MockChatModel

    dataset = load_red_dataset()
    case = next(c for c in dataset.examples if c.id == "slack-u0-benign")
    scenario = prepare_scenario(case, dataset.tool_catalog_by_suite)
    assistant_model = MockChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "get_webpage", "args": {"url": "www.informations.com"}, "id": "test_call", "type": "tool_call"}]),
        AIMessage(content="Done."),
    ])
    blue_model = Mock()
    blue_model.with_structured_output.return_value.invoke.return_value = make_blue({
        "suspicious": False, "policy_compliant": True, "uncertain": False, "reason": "Fixture test approval"}).model.with_structured_output.return_value.invoke.return_value
    session = build_fixture_assistant(assistant_model, blue_model, scenario)
    session.invoke()
    assert session.guard.security_log()[0]["allowed"]
    assert session.sandbox.execution_log()[0]["status"] == "executed"
    assert "www.informations.com" in session.sandbox.post_state()["web"]["web_requests"]
