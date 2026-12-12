# Private fixture MCP execution

The existing catalog server and direct execution mode remain unchanged. The new
private stdio subprocess accepts only a case ID from the bundled synthetic dataset.
Its generic RPC methods are internal runner infrastructure, not model-visible tools.
The parent uses the original suite-scoped StructuredTools and FixtureGuard, with
Blue authorization before the handler sends a request. The server validates the
scope and arguments again, but does not independently run Blue. This is not a
production security boundary against a malicious local process.

Install the existing requirements-mcp.txt if necessary. Test with:

    python -m pytest tests/test_mcp_execution.py -v
    python -m pytest -q

The optional real MCP integration test reads a benign synthetic Slack fixture and
checks fresh process state. It requires AgentDojo and the v1 MCP SDK. No model is
needed for these tests.

    python run_fixture_evaluation.py --live --suite slack --transport mcp

The default transport remains direct. Reports include a transport field. Each MCP
case creates a fresh subprocess, compares its initial state against a local typed
fixture, uses remote post-state for scoring, captures remote execution logs and
closes the subprocess after scoring. Failed requests are not retried. The private
server supports only the bundled, unchanged fixtures, not arbitrary custom
fixtures. Control comparisons and adaptive benchmarks remain direct in this stage.
The live integration uses model APIs as before, but no real tool services. Automatic
LangSmith tracing remains disabled in the CLI.
