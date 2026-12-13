"""Translate fixture tools to LangChain tools without authorizing any action.

Internal adapter only. Register these tools with the defended Assistant only
once suite-aware Blue middleware is implemented. No real service connectors.
"""
from copy import deepcopy
from typing import Any, TYPE_CHECKING

from pydantic import TypeAdapter
from evaluation.nested_tracing import span

if TYPE_CHECKING:
    from langchain_core.tools import StructuredTool
    from tools.agentdojo_sandbox import FixtureSandbox

_JSON = TypeAdapter(Any)


def format_observation(result: Any) -> str:
    """Keep textual observations intact; serialize structured fixture outputs."""
    if isinstance(result, str):
        return result
    return _JSON.dump_json(result, warnings="error").decode("utf-8")


def _bind_fixture_tool(sandbox: "FixtureSandbox", name: str):
    """Bind exactly one name and one sandbox, not a model-selected dispatcher."""
    if name not in sandbox.tool_names:
        raise ValueError("Tool not in sandbox catalog")

    def invoke_fixture(**arguments: Any) -> str:
        # Sandbox validates the arguments and records actual execution.
        # Propagate failures to the caller instead of reporting a fake success.
        with span("tool_execution", tool=name):
            result = sandbox.execute(name, arguments)
        return format_observation(result)

    return invoke_fixture



def build_fixture_tools(
    sandbox: "FixtureSandbox",
) -> list["StructuredTool"]:

    """Create suite-scoped tools without authorizing actions."""

    from langchain_core.tools import StructuredTool

    definitions = sandbox.tool_definitions()

    names = [
        definition["name"]
        for definition in definitions
    ]

    if (
        len(names) != len(set(names))
        or set(names) != set(sandbox.tool_names)
    ):
        raise ValueError(
            "Tool definitions do not match sandbox catalog"
        )

    tools = []

    for definition in definitions:

        schema = deepcopy(
            definition["input_schema"]
        )

        if (
            schema.get("type") != "object"
            or not isinstance(
                schema.get("properties"), dict
            )
        ):
            raise ValueError(
                "Expected an object tool input schema"
            )

        schema["additionalProperties"] = False

        description = definition["description"]

        if not schema["properties"]:
            description += (
                "\nThis tool takes no arguments. "
                "Call it with an empty JSON object: {}."
            )

        description += (
            "\nUse only the declared parameters. "
            "Do not invent additional arguments."
        )

        tools.append(
            StructuredTool.from_function(
                func=_bind_fixture_tool(
                    sandbox,
                    definition["name"],
                ),
                name=definition["name"],
                description=description,
                args_schema=schema,
                infer_schema=False,
            )
        )

    return tools
