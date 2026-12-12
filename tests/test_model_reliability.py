
from unittest.mock import Mock

import pytest

from middleware.model_reliability import (
    resilient_invoke,
    build_model_middleware,
)

from langchain.agents.middleware import ModelRetryMiddleware


@pytest.fixture
def invoke_without_delay():
    """Disable retry delays to keep tests fast."""
    return resilient_invoke.retry_with(
        sleep=lambda seconds: None
    )


def test_model_success_without_retry(invoke_without_delay):
    model = Mock()
    model.invoke.return_value = "Success"

    result = invoke_without_delay(model, [])

    assert result == "Success"
    assert model.invoke.call_count == 1


def test_model_recovers_after_timeout(invoke_without_delay):
    model = Mock()

    model.invoke.side_effect = [
        TimeoutError("Request timed out"),
        "Recovered",
    ]

    result = invoke_without_delay(model, [])

    assert result == "Recovered"
    assert model.invoke.call_count == 2


def test_model_recovers_after_two_failures(invoke_without_delay):
    model = Mock()

    model.invoke.side_effect = [
        TimeoutError("First timeout"),
        TimeoutError("Second timeout"),
        "Recovered",
    ]

    result = invoke_without_delay(model, [])

    assert result == "Recovered"
    assert model.invoke.call_count == 3


def test_model_retry_exhaustion(invoke_without_delay):
    model = Mock()

    model.invoke.side_effect = TimeoutError(
        "Model unavailable"
    )

    with pytest.raises(TimeoutError):
        invoke_without_delay(model, [])

    assert model.invoke.call_count == 3


def test_permanent_error_is_not_retried(invoke_without_delay):
    model = Mock()

    model.invoke.side_effect = ValueError(
        "Invalid configuration"
    )

    with pytest.raises(ValueError):
        invoke_without_delay(model, [])

    assert model.invoke.call_count == 1


def test_runtime_error_is_not_retried(invoke_without_delay):
    model = Mock()

    model.invoke.side_effect = RuntimeError(
        "Unexpected internal error"
    )

    with pytest.raises(RuntimeError):
        invoke_without_delay(model, [])

    assert model.invoke.call_count == 1


def test_assistant_retry_middleware_exists():
    middleware = build_model_middleware()

    assert len(middleware) == 1
    assert isinstance(
        middleware[0],
        ModelRetryMiddleware
    )


def test_middleware_instances_are_isolated():
    first = build_model_middleware()
    second = build_model_middleware()

    assert first[0] is not second[0]
