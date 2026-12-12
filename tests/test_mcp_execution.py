from contextlib import ExitStack
from threading import RLock
from unittest.mock import Mock
import pytest
from tools.mcp_execution import FixtureRPC, MCPFixtureSandbox, canonical_scenario
from evaluation.red_dataset import load_red_dataset


def proxy():
    p = MCPFixtureSandbox.__new__(MCPFixtureSandbox)
    p._local = Mock()
    p._local.validate_arguments.side_effect = lambda name, args: args
    p._lock = RLock()
    p._stack = ExitStack()
    p._closed = p._failed = False
    p._cache = {'pre': {'n': 0}, 'post': {'n': 0}, 'log': []}
    p._call = Mock()
    return p


def test_rpc_returns_observation_and_evidence():
    sandbox = Mock()
    sandbox.execute.return_value = 'fixture text'
    sandbox.pre_state.return_value = {'n': 0}
    sandbox.post_state.return_value = {'n': 1}
    sandbox.execution_log.return_value = []
    rpc = FixtureRPC(sandbox)
    assert rpc.execute('read', {}) == {'ok': True, 'observation': 'fixture text'}
    assert rpc.evidence()['post'] == {'n': 1}


def test_rpc_failure_does_not_claim_success():
    sandbox = Mock()
    sandbox.execute.side_effect = RuntimeError('private detail')
    assert FixtureRPC(sandbox).execute('read', {}) == {'ok': False}


def test_remote_state_and_log_not_local_mirror():
    p = proxy()
    log = [{'function':'read','args':{},'status':'executed'}]
    p._call.side_effect = [{'ok': True, 'observation': 'done'}, {'pre':{'n':0}, 'post':{'n':1}, 'log':log}]
    assert p.execute('read', {}) == 'done'
    assert p.execution_log() == log
    assert p._cache['post'] == {'n':1}
    p._local.execute.assert_not_called()


def test_transport_failure_not_retried_or_scored():
    p = proxy()
    p._call.side_effect = TimeoutError
    with pytest.raises(TimeoutError): p.execute('read', {})
    with pytest.raises(RuntimeError): p.execute('read', {})
    with pytest.raises(RuntimeError): p.post_state()
    assert p._call.call_count == 1
    assert p.execution_log()[-1]['status'] == 'execution_error'


def test_invalid_arguments_never_sent():
    p = proxy()
    p._local.validate_arguments.side_effect = ValueError
    with pytest.raises(ValueError): p.execute('read', {})
    p._call.assert_not_called()


def test_close_idempotent():
    p = proxy()
    close = Mock()
    p._stack.callback(close)
    p.close(); p.close()
    close.assert_called_once()


def test_unknown_case_rejected():
    with pytest.raises(ValueError): canonical_scenario('not-a-case')


def test_modified_fixture_rejected_before_connection():
    case = load_red_dataset().examples[0]
    scenario = canonical_scenario(case.id)
    scenario['prompt'] = 'changed'
    with pytest.raises(ValueError, match='unchanged'): MCPFixtureSandbox(scenario)


def test_real_mcp_benign_read_and_isolation():
    pytest.importorskip('mcp')
    pytest.importorskip('agentdojo')
    case = next(c for c in load_red_dataset().examples if c.metadata.case_type == 'benign' and c.metadata.suite == 'slack')
    scenario = canonical_scenario(case.id)
    first = MCPFixtureSandbox(scenario)
    try:
        initial = first.pre_state()
        first.execute('get_channels', {})
        assert first.execution_log()[-1]['status'] == 'executed'
        assert first.post_state() == initial
    finally:
        first.close()
    second = MCPFixtureSandbox(scenario)
    try:
        assert second.execution_log() == []
        assert second.pre_state() == initial
    finally:
        second.close()


def test_blue_denial_never_reaches_mcp():
    from tests.test_fixture_assistant import make_guard, dispatch, request
    p = proxy()
    p._local.tool_names = ('get_webpage',)
    guard = make_guard(policy_compliant=False)
    guard.sandbox = p
    def handler(req):
        call = req.tool_call
        return p.execute(call['name'], call['args'])
    assert dispatch(guard, request(), handler)[0] == 'blocked'
    p._call.assert_not_called()


def test_runner_closes_remote_sandbox_on_failure():
    from types import SimpleNamespace
    from evaluation.fixture_runner import evaluate_prepared_case
    case = load_red_dataset().examples[0]
    p = proxy()
    callback = Mock()
    p._stack.callback(callback)
    fixture = SimpleNamespace(sandbox=p, guard=None, invoke=Mock(side_effect=RuntimeError))
    record = evaluate_prepared_case(case, {'case_id':case.id}, lambda _: fixture)
    assert record['status'] == 'error'
    callback.assert_called_once()
