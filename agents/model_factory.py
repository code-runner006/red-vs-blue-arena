
import os

from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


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
        max_retries=0
    )


def create_assistant_model():
    return create_model("ASSISTANT_MODEL")


def create_blue_model():
    return create_model("BLUE_MODEL")


def create_optional_fallback(model_variable: str):

    if not os.getenv(model_variable, "").strip():
        return None

    return create_model(model_variable)