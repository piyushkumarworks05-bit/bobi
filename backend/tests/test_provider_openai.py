import httpx
import pytest

from analyst_engine.analysis.providers import (
    GeminiProvider,
    OpenAICompatibleProvider,
    default_provider,
)
from analyst_engine.errors import EngineError

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
SCHEMA = {"type": "object"}


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_missing_key_sends_nothing(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    calls = []
    p = OpenAICompatibleProvider(client=client(lambda r: calls.append(r)))
    with pytest.raises(EngineError, match="OPENAI_API_KEY"):
        p.complete(MESSAGES, SCHEMA)
    assert calls == []


def test_success_payload_and_headers(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"total_tokens": 10},
            },
        )

    p = OpenAICompatibleProvider(client=client(handler))
    assert p.complete(MESSAGES, SCHEMA) == '{"ok": true}'
    assert seen["url"].endswith("/chat/completions")
    assert seen["auth"] == "Bearer synthetic-key"
    assert b"json_schema" in seen["body"]


def test_errors_never_echo_upstream_text(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    p = OpenAICompatibleProvider(
        client=client(lambda r: httpx.Response(401, text="secret synthetic-key echoed"))
    )
    with pytest.raises(EngineError) as info:
        p.complete(MESSAGES, SCHEMA)
    assert "synthetic-key" not in str(info.value)
    assert "401" in str(info.value)


def test_rate_limit_retries_then_fails(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    n = {"calls": 0}

    def handler(request):
        n["calls"] += 1
        return httpx.Response(429)

    p = OpenAICompatibleProvider(retries=1, client=client(handler), sleeper=lambda s: None)
    with pytest.raises(EngineError, match="rate limited"):
        p.complete(MESSAGES, SCHEMA)
    assert n["calls"] == 2


def test_token_budget_blocks_before_any_request(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    calls = []
    p = OpenAICompatibleProvider(token_budget=10, client=client(lambda r: calls.append(r)))
    with pytest.raises(EngineError, match="token budget"):
        p.complete(MESSAGES, SCHEMA)
    assert calls == []


def test_insecure_base_url_rejected():
    with pytest.raises(EngineError, match="HTTPS"):
        OpenAICompatibleProvider(base_url="http://example.com/v1")


def test_default_provider_selection(monkeypatch):
    monkeypatch.delenv("ANALYST_PROVIDER", raising=False)
    assert isinstance(default_provider(), GeminiProvider)
    monkeypatch.setenv("ANALYST_PROVIDER", "openai")
    assert isinstance(default_provider(), OpenAICompatibleProvider)
    monkeypatch.setenv("ANALYST_PROVIDER", "nonsense")
    with pytest.raises(EngineError):
        default_provider()
