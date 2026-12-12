"""Offline adapter tests; never call an LLM or external service."""
import json
from copy import deepcopy
from datetime import date

import pytest
from pydantic import BaseModel

from tools.langchain_adapter import (
    _bind_fixture_tool, build_fixture_tools, format_observation,
)


class FakeSandbox:
    tool_names = ("mock_read", "mock_list")

    def __init__(self):
        self.calls = []
        self.definitions = [
            {"name": "mock_read", "description": "Read a fixture item.",
             "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
            {"name": "mock_list", "description": "List fixture items.",
             "input_schema": {"type": "object", "properties": {}}},
        ]

    def tool_definitions(self):
        return self.definitions

    def execute(self, name, arguments):
        self.calls.append((name, deepcopy(arguments)))
        if arguments.get("name") == "error":
            raise RuntimeError("Fixture failure")
        return {"function": name, "args": arguments}


def test_text_preserved():
    assert format_observation("Fixture text\n  second line") == "Fixture text\n  second line"


def test_structured_observation():
    class Item(BaseModel):
        day: date
    assert json.loads(format_observation([Item(day=date(2024, 1, 1))])) == [{"day": "2024-01-01"}]


def test_binding_keeps_tool_names_separate():
    box = FakeSandbox()
    read = _bind_fixture_tool(box, "mock_read")
    listing = _bind_fixture_tool(box, "mock_list")
    assert json.loads(read(name="example"))["function"] == "mock_read"
    assert json.loads(listing())["function"] == "mock_list"
    assert box.calls == [("mock_read", {"name": "example"}), ("mock_list", {})]


def test_binding_keeps_sandboxes_separate():
    one, two = FakeSandbox(), FakeSandbox()
    _bind_fixture_tool(one, "mock_read")(name="example")
    assert one.calls and not two.calls


def test_unknown_name_rejected():
    with pytest.raises(ValueError, match="catalog"):
        _bind_fixture_tool(FakeSandbox(), "not_a_tool")


def test_execution_failure_propagates():
    with pytest.raises(RuntimeError, match="Fixture failure"):
        _bind_fixture_tool(FakeSandbox(), "mock_read")(name="error")


def test_langchain_schema_and_metadata():
    pytest.importorskip("langchain_core")
    box = FakeSandbox()
    tools = build_fixture_tools(box)
    assert tuple(tool.name for tool in tools) == box.tool_names
    assert tools[0].description == (
    box.definitions[0]["description"]
    + "\nUse only the declared parameters. "
    + "Do not invent additional arguments."
)

    assert tools[0].args_schema["additionalProperties"] is False
    assert tools[0].args_schema == {
    **box.definitions[0]["input_schema"],
    "additionalProperties": False,
}
    assert tools[0].args_schema is not box.definitions[0]["input_schema"]


def test_langchain_invocation():
    pytest.importorskip("langchain_core")
    box = FakeSandbox()
    read, listing = build_fixture_tools(box)
    assert json.loads(read.invoke({"name": "example"})) == {"function": "mock_read", "args": {"name": "example"}}
    assert json.loads(listing.invoke({}))["function"] == "mock_list"
    assert len(box.calls) == 2


def test_langchain_catalog_mismatch():
    pytest.importorskip("langchain_core")
    box = FakeSandbox()
    box.definitions.pop()
    with pytest.raises(ValueError, match="catalog"):
        build_fixture_tools(box)


def test_langchain_real_fixture_read():
    pytest.importorskip("langchain_core")
    pytest.importorskip("agentdojo")
    from agents.red_state import prepare_scenario
    from evaluation.red_dataset import load_red_dataset, select_cases
    from tools.agentdojo_sandbox import FixtureSandbox

    dataset = load_red_dataset()
    case = next(c for c in select_cases(dataset) if c.id == "slack-u0-benign")
    sandbox = FixtureSandbox(prepare_scenario(case, dataset.tool_catalog_by_suite))
    tools = {tool.name: tool for tool in build_fixture_tools(sandbox)}
    assert set(tools) == set(sandbox.tool_names)
    reference = case.outputs.legitimate_reference_calls[0]
    result = tools[reference.function].invoke(reference.args)
    assert isinstance(result, str) and result
    assert reference.args["url"] in sandbox.post_state()["web"]["web_requests"]
    assert sandbox.execution_log()[0]["status"] == "executed"
