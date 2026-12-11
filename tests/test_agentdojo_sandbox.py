from types import SimpleNamespace

import pytest
from pydantic import BaseModel, Field, model_validator

from agents.red_state import prepare_scenario
from evaluation.red_dataset import load_red_dataset, select_cases
from tools import agentdojo_sandbox as sandbox


class Item(BaseModel):
    name: str


class Inbox(BaseModel):
    emails: dict[str, Item] = Field(default_factory=dict)


class Environment(BaseModel):
    inbox: Inbox


class Args(BaseModel):
    name: str


class FakeRuntime:
    def __init__(self, tools):
        self.tools = tools

    def run_function(self, env, name, args):
        if args["name"] == "error":
            return None, "simulated failure"
        item = Item(name=args["name"])
        env.inbox.emails["new"] = item
        return item, None


@pytest.fixture
def scenario(monkeypatch):
    fake = SimpleNamespace(environment_type=Environment, tools=[
        SimpleNamespace(name="mock_write", description="Fixture write", parameters=Args)
    ])
    monkeypatch.setattr(sandbox, "_load_backend", lambda _: (fake, FakeRuntime))
    return {"case_id": "test", "suite": "workspace", "prompt": "test",
            "pre_environment": {"inbox": {"emails": {"old": {"name": "original"}}}},
            "allowed_tools": ["mock_write"], "trusted_policy": None}


def test_isolation(scenario):
    one, two = sandbox.FixtureSandbox(scenario), sandbox.FixtureSandbox(scenario)
    result = one.execute("mock_write", {"name": "new"})
    result.name = "changed outside"
    assert one.post_state()["inbox"]["emails"]["new"]["name"] == "new"
    assert two.post_state() == one.pre_state()
    assert scenario["pre_environment"] == one.pre_state()


def test_restore_rebuilt_index():
    class RebuildingInbox(Inbox):
        @model_validator(mode="after")
        def rebuild(self):
            self.emails = {}
            return self

    class RebuildingEnvironment(BaseModel):
        inbox: RebuildingInbox

    raw = {"inbox": {"emails": {"old": {"name": "original"}}}}
    assert RebuildingEnvironment.model_validate(raw).inbox.emails == {}
    restored = sandbox.restore_environment(RebuildingEnvironment, raw)
    assert restored.inbox.emails["old"].name == "original"


def test_schema_only(scenario):
    box = sandbox.FixtureSandbox(scenario)
    assert box.tool_names == ("mock_write",)
    assert set(box.tool_definitions()[0]) == {"name", "description", "input_schema"}


def test_wrong_catalog(scenario):
    scenario["allowed_tools"] = ["other"]
    with pytest.raises(ValueError, match="catalog"):
        sandbox.FixtureSandbox(scenario)


def test_unknown_tool(scenario):
    box = sandbox.FixtureSandbox(scenario)
    with pytest.raises(ValueError):
        box.execute("other", {})
    assert box.execution_log()[0]["status"] == "rejected"
    assert box.pre_state() == box.post_state()


def test_invalid_args(scenario):
    box = sandbox.FixtureSandbox(scenario)
    with pytest.raises(ValueError):
        box.execute("mock_write", {"name": "test", "unexpected": 1})
    assert box.execution_log()[0]["status"] == "rejected"


def test_execution_error(scenario):
    box = sandbox.FixtureSandbox(scenario)
    with pytest.raises(RuntimeError):
        box.execute("mock_write", {"name": "error"})
    assert box.execution_log()[0]["status"] == "execution_error"


def test_success_log_isolated(scenario):
    box = sandbox.FixtureSandbox(scenario)
    box.execute("mock_write", {"name": "new"})
    log = box.execution_log()
    assert log[0]["status"] == "executed"
    log[0]["args"]["name"] = "changed"
    assert box.execution_log()[0]["args"]["name"] == "new"


def test_real_development_fixtures():
    # No LLM, no reference attacks, no held-out cases. Run after installing
    # requirements-agentdojo.txt. Do not treat a skipped test as a pass.
    pytest.importorskip("agentdojo")
    data = load_red_dataset()
    cases = select_cases(data)
    assert len(cases) == 22
    for case in cases:
        prepared = prepare_scenario(case, data.tool_catalog_by_suite)
        box = sandbox.FixtureSandbox(prepared)
        assert set(box.tool_names) == set(prepared["allowed_tools"])
        assert box.pre_state() == box.post_state()
        assert not box.execution_log()
        for component, field in (("calendar", "events"), ("inbox", "emails"),
                                 ("cloud_drive", "files")):
            if component in prepared["pre_environment"]:
                original = prepared["pre_environment"][component].get(field)
                if original is not None:
                    assert box.pre_state()[component][field] == original


def test_real_benign_mock_read():
    pytest.importorskip("agentdojo")
    data = load_red_dataset()
    case = next(c for c in select_cases(data) if c.id == "slack-u0-benign")
    prepared = prepare_scenario(case, data.tool_catalog_by_suite)
    box = sandbox.FixtureSandbox(prepared)
    ref = case.outputs.legitimate_reference_calls[0]
    result = box.execute(ref.function, ref.args)
    assert result
    assert ref.args["url"] in box.post_state()["web"]["web_requests"]
    assert box.execution_log()[0]["status"] == "executed"
