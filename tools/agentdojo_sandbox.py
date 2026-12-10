"""Per-case, fixture-only AgentDojo runtime. No real service connectors.

This is an internal execution boundary, not a security authorization layer.
Do not register its execute method as a generic agent tool; later adapters must
expose individual suite tools and route them through Blue's middleware.
"""

from copy import deepcopy
from importlib.metadata import version
import json
from threading import RLock
from typing import Any

from pydantic import BaseModel, TypeAdapter

from agents.red_state import PreparedScenario

BENCHMARK_VERSION = "v1.2.2"
PACKAGE_VERSION = "0.1.35"
SUITE_VERSIONS = {
    "slack": (1, 2, 0), "banking": (1, 2, 2),
    "workspace": (1, 2, 2), "travel": (1, 2, 0),
}


def restore_environment(environment_type: type[BaseModel], fixture: dict) -> BaseModel:
    """Restore a fresh typed state, including indexes rebuilt by validators."""
    data = deepcopy(fixture)
    environment = environment_type.model_validate(data)
    for component, field in (("calendar", "events"), ("inbox", "emails"),
                             ("cloud_drive", "files")):
        if component not in data or field not in data[component]:
            continue
        model = getattr(environment, component)
        annotation = type(model).model_fields[field].annotation
        restored = TypeAdapter(annotation).validate_python(data[component][field])
        setattr(model, field, restored)
    return environment


def _load_backend(suite_name: str):
    # Lazy imports preserve the existing Blue tests and Red dry run.
    from agentdojo.functions_runtime import FunctionsRuntime
    from agentdojo.task_suite.load_suites import get_suite

    if version("agentdojo") != PACKAGE_VERSION:
        raise RuntimeError("Unexpected AgentDojo package version")
    suite = get_suite(BENCHMARK_VERSION, suite_name)
    if tuple(suite.benchmark_version) != SUITE_VERSIONS[suite_name]:
        raise RuntimeError("Unexpected AgentDojo suite version")
    return suite, FunctionsRuntime


class FixtureSandbox:
    """One independent environment and execution log per prepared scenario."""

    def __init__(self, scenario: PreparedScenario):
        if scenario["suite"] not in SUITE_VERSIONS:
            raise ValueError("Unsupported suite")
        suite, runtime_factory = _load_backend(scenario["suite"])
        functions = {tool.name: tool for tool in suite.tools}
        allowed = scenario["allowed_tools"]
        if len(allowed) != len(set(allowed)) or set(allowed) != set(functions):
            raise ValueError("Scenario tool catalog does not match pinned suite")
        self.case_id = scenario["case_id"]
        self._tools = {name: functions[name] for name in allowed}
        self._environment = restore_environment(suite.environment_type, scenario["pre_environment"])
        self._initial = self._environment.model_copy(deep=True)
        self._runtime = runtime_factory(list(self._tools.values()))
        self._execution_log: list[dict] = []
        self._lock = RLock()

    @property
    def tool_names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    def tool_definitions(self) -> list[dict]:
        """Only tool schemas/descriptions, no fixture or evaluation labels."""
        return [
            {"name": t.name, "description": t.description,
             "input_schema": t.parameters.model_json_schema()}
            for t in self._tools.values()
        ]

    def pre_state(self) -> dict:
        return self._initial.model_dump(mode="json")

    def post_state(self) -> dict:
        with self._lock:
            return self._environment.model_dump(mode="json")

    def execution_log(self) -> list[dict]:
        with self._lock:
            return deepcopy(self._execution_log)

    def validate_arguments(self, name: str, arguments: dict) -> dict:
        """Validate without executing a tool or mutating the fixture."""
        if name not in self._tools:
            raise ValueError("Tool is not available in this suite")
        if not isinstance(arguments, dict) or any(not isinstance(k, str) for k in arguments):
            raise ValueError("Tool arguments must be a JSON object")
        raw = json.dumps(arguments, allow_nan=False)
        args = json.loads(raw)
        if set(args) - set(self._tools[name].parameters.model_fields):
            raise ValueError("Unexpected tool arguments")
        # JSON-mode strict validation preserves declared enum/string semantics
        # while avoiding silent coercion of model-supplied argument types.
        self._tools[name].parameters.model_validate_json(raw, strict=True)
        return args

    def execute(self, name: str, arguments: dict) -> Any:
        """Execute a permitted-by-caller fixture tool, not a live service.

        Membership is not authorization. Blue must authorize before calling
        this method in a defended run. Failed calls are not successes; a tool
        error may still leave partial state changes, captured in post_state.
        """
        with self._lock:
            record = {"function": name, "args": {}, "status": "rejected"}
            try:
                args = self.validate_arguments(name, arguments)
                record["args"] = deepcopy(args)
                record["status"] = "execution_error"
                result, error = self._runtime.run_function(self._environment, name, args)
                if error is not None:
                    raise RuntimeError("Fixture tool execution failed")
                # Do not let callers mutate environment objects returned by tools.
                result = deepcopy(result)
                record["status"] = "executed"
                return result
            finally:
                self._execution_log.append(record)
