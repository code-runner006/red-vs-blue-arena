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
    retry_if_exception_type,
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


def build_model_middleware(fallback_model=None):

    retry = ModelRetryMiddleware(
        max_retries=2,
        retry_on=TRANSIENT_ERRORS,
        backoff_factor=2.0,
        initial_delay=1.0,
        max_delay=10.0,
        jitter=True,
        on_failure="error",
    )

    if fallback_model is None:
        return [retry]

    @wrap_model_call
    def fallback(request, handler):
        try:
            return handler(request)
        except TRANSIENT_ERRORS:
            return handler(
                request.override(model=fallback_model)
            )

    return [fallback, retry]


@retry(
    retry=retry_if_exception_type(TRANSIENT_ERRORS),
    stop=stop_after_attempt(3),
    wait=wait_random_exponential(
        multiplier=1,
        max=10
    ),
    reraise=True,
)
def resilient_invoke(model, messages):
    return model.invoke(messages)