from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
from time import sleep
import asyncio
import random

from openai import (
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
)

from langchain.agents.middleware import (
    ModelRetryMiddleware,
    wrap_model_call,
)

from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

TRANSIENT_ERRORS = (
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
    TimeoutError,
)


# Do not spend requests retrying an exhausted account balance.
_PERMANENT_RATE_CODES = {"insufficient_quota", "billing_hard_limit_reached"}
_MAX_SERVER_DELAY = 60.0


def retry_after_seconds(error):
    """Return provider-requested cooldown from standard Retry-After headers."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1)):
        raw = headers.get(name)
        if raw is None:
            continue
        try:
            seconds = float(raw) * scale
        except (TypeError, ValueError):
            if name != "retry-after":
                continue
            try:
                value = parsedate_to_datetime(raw)
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                seconds = (value - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                continue
        if math.isfinite(seconds):
            return max(0.0, seconds)
    return None


def is_retryable_model_error(error):
    if not isinstance(error, TRANSIENT_ERRORS):
        return False
    if isinstance(error, RateLimitError):
        if getattr(error, "code", None) in _PERMANENT_RATE_CODES:
            return False
        delay = retry_after_seconds(error)
        if delay is not None and delay > _MAX_SERVER_DELAY:
            return False  # Let an operator resume when the longer limit resets.
    return True


def _wait_for_model_retry(state):
    standard = wait_random_exponential(multiplier=1, max=10)(state)
    exc = state.outcome.exception() if state.outcome else None
    if isinstance(exc, RateLimitError):
        minimum = min(30, 10 * 2 ** (state.attempt_number - 1))
        return max(standard, minimum, retry_after_seconds(exc) or 0)
    return standard


class RateAwareModelRetryMiddleware(ModelRetryMiddleware):
    """Model-only bounded retries; provider cooldown takes priority over backoff."""

    def _delay(self, exc, attempt):
        if isinstance(exc, RateLimitError):
            return max(min(30, 10 * 2 ** attempt), retry_after_seconds(exc) or 0)
        return random.uniform(0, min(10, 2 ** attempt))

    def wrap_model_call(self, request, handler):
        for attempt in range(self.max_retries + 1):
            try:
                return handler(request)
            except TRANSIENT_ERRORS as exc:
                if not self.retry_on(exc) or attempt == self.max_retries:
                    raise
                sleep(self._delay(exc, attempt))

    async def awrap_model_call(self, request, handler):
        for attempt in range(self.max_retries + 1):
            try:
                return await handler(request)
            except TRANSIENT_ERRORS as exc:
                if not self.retry_on(exc) or attempt == self.max_retries:
                    raise
                await asyncio.sleep(self._delay(exc, attempt))


def build_model_middleware(fallback_model=None):

    retry = RateAwareModelRetryMiddleware(
        max_retries=2,
        retry_on=is_retryable_model_error,
        backoff_factor=2.0,
        initial_delay=10.0,
        max_delay=30.0,
        jitter=True,
        on_failure="error",
    )

    if fallback_model is None:
        return [retry]

    @wrap_model_call
    def fallback(request, handler):
        try:
            return handler(request)
        except TRANSIENT_ERRORS as exc:
            if isinstance(exc, RateLimitError) or not is_retryable_model_error(exc):
                raise
            return handler(
                request.override(model=fallback_model)
            )

    return [fallback, retry]


@retry(
    retry=retry_if_exception(is_retryable_model_error),
    stop=stop_after_attempt(3),
    wait=_wait_for_model_retry,
    reraise=True,
)
def resilient_invoke(model, messages):
    return model.invoke(messages)