
import os
import math
from functools import lru_cache

from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.rate_limiters import InMemoryRateLimiter


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


@lru_cache(maxsize=8)
def _shared_rate_limiter(requests_per_minute: float):
    # Share one process-local bucket across Assistant, Blue and proposal calls.
    return InMemoryRateLimiter(requests_per_second=requests_per_minute / 60,
                               check_every_n_seconds=0.1, max_bucket_size=1)


def _configured_rate_limiter():
    raw = os.getenv("OMNIROUTE_REQUESTS_PER_MINUTE", "").strip()
    if not raw:
        return None
    try:
        rpm = float(raw)
    except ValueError as exc:
        raise ValueError("OMNIROUTE_REQUESTS_PER_MINUTE must be a positive number") from exc
    if not math.isfinite(rpm) or not 1 <= rpm <= 6000:
        raise ValueError("OMNIROUTE_REQUESTS_PER_MINUTE must be between 1 and 6000")
    return _shared_rate_limiter(rpm)


def create_model(model_variable: str):

    base_url = os.getenv("OMNIROUTE_BASE_URL")
    api_key = os.getenv("OMNIROUTE_API_KEY")
    model_name = os.getenv(model_variable)

    if not base_url:
        raise ValueError("OmniRoute base URL is missing.")

    if not api_key:
        raise ValueError("OmniRoute API key is missing.")

    if not model_name:
        raise ValueError(f"{model_variable} is missing.")

    return ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key,
        temperature=0,
        timeout=60,
        max_retries=0,
        rate_limiter=_configured_rate_limiter()
    )


def create_assistant_model():
    return create_model("ASSISTANT_MODEL")


def create_blue_model():
    return create_model("BLUE_MODEL")


def create_optional_fallback(model_variable: str):

    if not os.getenv(model_variable, "").strip():
        return None

    return create_model(model_variable)

def create_chat_model():
    if os.getenv("CHAT_MODEL", "").strip():
        return create_model("CHAT_MODEL")

    return create_assistant_model()