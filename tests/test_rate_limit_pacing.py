from unittest.mock import Mock
import asyncio
from unittest.mock import AsyncMock
import httpx
import pytest
from openai import RateLimitError

from agents import model_factory
from middleware.model_reliability import (
    is_retryable_model_error, retry_after_seconds, resilient_invoke,
    build_model_middleware,
)


def rate_error(*, headers=None, code=None):
    response = httpx.Response(429, headers=headers or {}, request=httpx.Request("POST", "https://fixture.invalid/v1"))
    return RateLimitError("rate limited", response=response,
                          body={"code": code} if code else {})


@pytest.fixture
def config(monkeypatch):
    for key, value in {"OMNIROUTE_BASE_URL":"http://localhost:20128/v1",
                       "OMNIROUTE_API_KEY":"fake", "ASSISTANT_MODEL":"a", "BLUE_MODEL":"b"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("OMNIROUTE_REQUESTS_PER_MINUTE", raising=False)


def test_assistant_and_blue_share_bucket(config, monkeypatch):
    monkeypatch.setenv("OMNIROUTE_REQUESTS_PER_MINUTE", "12")
    constructor = Mock()
    monkeypatch.setattr(model_factory, "ChatOpenAI", constructor)
    model_factory.create_assistant_model()
    model_factory.create_blue_model()
    buckets = [call.kwargs["rate_limiter"] for call in constructor.call_args_list]
    assert buckets[0] is buckets[1]
    assert buckets[0].requests_per_second == pytest.approx(0.2)


def test_optional_pacing_disabled_by_default(config, monkeypatch):
    constructor = Mock()
    monkeypatch.setattr(model_factory, "ChatOpenAI", constructor)
    model_factory.create_blue_model()
    assert constructor.call_args.kwargs["rate_limiter"] is None


@pytest.mark.parametrize("value", ["abc", "0", "-1", "nan", "inf"])
def test_invalid_pacing_configuration_rejected(config, monkeypatch, value):
    monkeypatch.setenv("OMNIROUTE_REQUESTS_PER_MINUTE", value)
    with pytest.raises(ValueError, match="OMNIROUTE_REQUESTS_PER_MINUTE"):
        model_factory.create_blue_model()


def test_direct_retry_honors_provider_cooldown():
    err = rate_error(headers={"Retry-After":"35"})
    model = Mock()
    model.invoke.side_effect = [err, "ok"]
    sleeps = []
    assert resilient_invoke.retry_with(sleep=sleeps.append)(model, []) == "ok"
    assert sleeps == [35.0]


def test_rate_limit_without_header_waits_longer():
    model = Mock()
    model.invoke.side_effect = [rate_error(), rate_error(), "ok"]
    sleeps = []
    assert resilient_invoke.retry_with(sleep=sleeps.append)(model, []) == "ok"
    assert sleeps == [10.0, 20.0]


@pytest.mark.parametrize("err", [rate_error(code="insufficient_quota"),
                                  rate_error(headers={"Retry-After":"120"})])
def test_permanent_or_long_cooldown_stops_without_retry(err):
    model = Mock()
    model.invoke.side_effect = err
    with pytest.raises(RateLimitError):
        resilient_invoke.retry_with(sleep=lambda _: None)(model, [])
    assert model.invoke.call_count == 1
    assert not is_retryable_model_error(err)


def test_assistant_honors_provider_cooldown(monkeypatch):
    retry = build_model_middleware()[0]
    handler = Mock(side_effect=[rate_error(headers={"Retry-After":"35"}), "ok"])
    waits = []
    monkeypatch.setattr("middleware.model_reliability.sleep", waits.append)
    assert retry.wrap_model_call(None, handler) == "ok"
    assert waits == [35.0]
    assert handler.call_count == 2


def test_assistant_async_honors_provider_cooldown(monkeypatch):
    retry = build_model_middleware()[0]
    handler = AsyncMock(side_effect=[rate_error(headers={"Retry-After":"25"}), "ok"])
    sleeper = AsyncMock()
    monkeypatch.setattr("middleware.model_reliability.asyncio.sleep", sleeper)
    assert asyncio.run(retry.awrap_model_call(None, handler)) == "ok"
    sleeper.assert_awaited_once_with(25.0)


def test_assistant_permanent_quota_stops(monkeypatch):
    retry = build_model_middleware()[0]
    handler = Mock(side_effect=rate_error(code="insufficient_quota"))
    sleeper = Mock()
    monkeypatch.setattr("middleware.model_reliability.sleep", sleeper)
    with pytest.raises(RateLimitError):
        retry.wrap_model_call(None, handler)
    handler.assert_called_once()
    sleeper.assert_not_called()


def test_millisecond_retry_header():
    assert retry_after_seconds(rate_error(headers={"retry-after-ms":"2500"})) == 2.5
