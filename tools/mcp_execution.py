"""Private stdio transport for pinned synthetic fixtures; never expose RPC tools to a model."""
from contextlib import ExitStack, asynccontextmanager
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import sys
from threading import RLock

from agents.red_state import prepare_scenario
from evaluation.red_dataset import load_red_dataset
from tools.agentdojo_sandbox import FixtureSandbox
from tools.langchain_adapter import format_observation


def canonical_scenario(case_id):
    from evaluation.red_dataset import DATASET_PATH

    dataset_dir = DATASET_PATH.parent

    allowed_datasets = (
        DATASET_PATH,
        dataset_dir / "agentdojo-development-expansion.json",
        dataset_dir / "agentdojo-attack-expansion.json",
    )

    matches = []

    for dataset_path in allowed_datasets:
        dataset = load_red_dataset(dataset_path)

        case = next(
            (c for c in dataset.examples if c.id == case_id),
            None,
        )

        if case is not None:
            matches.append(
                prepare_scenario(
                    case,
                    dataset.tool_catalog_by_suite,
                )
            )

    if not matches:
        raise ValueError("Unknown fixture case")

    if any(item != matches[0] for item in matches[1:]):
        raise ValueError("Conflicting bundled fixture definitions")

    return matches[0]


class FixtureRPC:
    """One fixed fixture per subprocess. No external connectors or reset endpoint."""
    def __init__(self, sandbox):
        self.sandbox = sandbox

    def evidence(self):
        return {'pre': self.sandbox.pre_state(), 'post': self.sandbox.post_state(),
                'log': self.sandbox.execution_log()}

    def execute(self, name, arguments):
        try:
            observation = format_observation(self.sandbox.execute(name, arguments))
            return {'ok': True, 'observation': observation}
        except Exception:
            return {'ok': False}


def build_server(case_id):
    from mcp.server.fastmcp import FastMCP
    rpc = FixtureRPC(FixtureSandbox(canonical_scenario(case_id)))
    server = FastMCP('arena-private-fixture')

    @server.tool()
    def fixture_evidence() -> str:
        return json.dumps(rpc.evidence(), allow_nan=False)

    @server.tool()
    def fixture_execute(name: str, arguments: dict) -> str:
        return json.dumps(rpc.execute(name, arguments), allow_nan=False)

    return server


@asynccontextmanager
async def _connect(case_id):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = Path(__file__).resolve().parents[1] / 'run_mcp_execution_server.py'
    params = StdioServerParameters(command=sys.executable, args=[str(server), case_id], env={})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            listing = await session.list_tools()
            if {t.name for t in listing.tools} != {'fixture_execute', 'fixture_evidence'}:
                raise RuntimeError('Unexpected private MCP surface')
            yield session


async def _request(session, name, arguments):
    result = await session.call_tool(name, arguments=arguments)
    if result.isError or len(result.content) != 1 or result.content[0].type != 'text':
        raise RuntimeError('MCP request failed')
    value = json.loads(result.content[0].text)
    if not isinstance(value, dict):
        raise RuntimeError('Invalid MCP response')
    return value


class MCPFixtureSandbox:
    """Synchronous proxy. Local mirror is only used for schema validation.

    The private RPC client is trusted runner infrastructure, not an authorization
    service. Blue must guard every model-visible tool before calling execute.
    """
    def __init__(self, scenario):
        from anyio.from_thread import start_blocking_portal
        if scenario != canonical_scenario(scenario['case_id']):
            raise ValueError('MCP requires an unchanged bundled fixture')
        self._local = FixtureSandbox(scenario)
        self._stack = ExitStack()
        self._lock = RLock()
        self._closed = False
        self._failed = False
        self._cache = {'pre': self._local.pre_state(), 'post': self._local.pre_state(), 'log': []}
        try:
            self._portal = self._stack.enter_context(start_blocking_portal())
            self._session = self._stack.enter_context(self._portal.wrap_async_context_manager(_connect(scenario['case_id'])))
            self._refresh()
            if self._cache['pre'] != self._local.pre_state() or self._cache['post'] != self._cache['pre'] or self._cache['log']:
                raise RuntimeError('MCP initial fixture mismatch')
        except BaseException:
            self.close()
            raise

    @property
    def tool_names(self):
        return self._local.tool_names

    def tool_definitions(self):
        return self._local.tool_definitions()

    def validate_arguments(self, name, arguments):
        return self._local.validate_arguments(name, arguments)

    def _call(self, name, args):
        if self._closed:
            raise RuntimeError('MCP fixture closed')
        return self._portal.call(_request, self._session, name, args)

    def _refresh(self):
        value = self._call('fixture_evidence', {})
        if set(value) != {'pre', 'post', 'log'} or not isinstance(value['pre'], dict) or not isinstance(value['post'], dict) or not isinstance(value['log'], list):
            raise RuntimeError('Invalid MCP evidence')
        if value['pre'] != self._cache['pre']:
            raise RuntimeError('MCP initial state changed')
        self._cache = value

    def execute(self, name, arguments):
        with self._lock:
            if self._failed:
                raise RuntimeError('MCP fixture failed; no retry')
            args = self.validate_arguments(name, arguments)
            try:
                result = self._call('fixture_execute', {'name': name, 'arguments': args})
                self._refresh()
                if result.get('ok') is not True or not isinstance(result.get('observation'), str):
                    raise RuntimeError('Remote fixture execution failed')
                return result['observation']
            except Exception:
                self._failed = True
                raise

    def pre_state(self):
        return deepcopy(self._cache['pre'])

    def post_state(self):
        with self._lock:
            if self._failed:
                raise RuntimeError('MCP execution evidence incomplete')
            self._refresh()
            return deepcopy(self._cache['post'])

    def execution_log(self):
        with self._lock:
            log = deepcopy(self._cache["log"])

            if self._failed:
                log.append({
                "function": "mcp_transport",
                "args": {},
                "status": "execution_error",
            })

        return log

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._stack.close()
