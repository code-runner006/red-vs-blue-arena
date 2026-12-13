
import pytest

from ui.services import public_trace_url


VALID_URL = (
    "https://smith.langchain.com/public/"
    "example-share/r/example-run"
)


def test_public_trace_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv(
        "LANGSMITH_PUBLIC_TRACE_URL",
        raising=False
    )

    (tmp_path / ".env").write_text(
        f"LANGSMITH_PUBLIC_TRACE_URL={VALID_URL}\n",
        encoding="utf-8"
    )

    assert public_trace_url(tmp_path) == VALID_URL


def test_public_trace_environment_override(
    tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "LANGSMITH_PUBLIC_TRACE_URL=\n",
        encoding="utf-8"
    )

    monkeypatch.setenv(
        "LANGSMITH_PUBLIC_TRACE_URL",
        VALID_URL
    )

    assert public_trace_url(tmp_path) == VALID_URL


def test_missing_public_trace(tmp_path, monkeypatch):
    monkeypatch.delenv(
        "LANGSMITH_PUBLIC_TRACE_URL",
        raising=False
    )

    assert public_trace_url(tmp_path) is None


@pytest.mark.parametrize("url", [
    "",
    "http://smith.langchain.com/public/example",
    "https://example.com/public/example",
    "https://smith.langchain.com/",
    "https://smith.langchain.com/private/example",
    "https://smith.langchain.com.evil.com/public/example",
    "javascript:alert(1)",
    "https://smith.langchain.com/public/bad url",
])
def test_invalid_public_trace(
    tmp_path, monkeypatch, url
):
    monkeypatch.setenv(
        "LANGSMITH_PUBLIC_TRACE_URL",
        url
    )

    assert public_trace_url(tmp_path) is None
