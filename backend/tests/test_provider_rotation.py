import httpx
import pytest
from analyst_engine.analysis.providers import default_provider, EngineError


@pytest.mark.parametrize("first,second", [(429, 503), (404, 410), (410, 404)])
def test_auto(monkeypatch, first, second):
    monkeypatch.delenv("ANALYST_PROVIDER", raising=False)
    for name in ("GEMINI", "GROQ", "NVIDIA"):
        monkeypatch.setenv(name + "_API_KEY", name.lower())
    calls = []

    def respond(req):
        calls.append(req.url.host)
        if req.url.host == "generativelanguage.googleapis.com":
            assert req.headers["x-goog-api-key"] == "gemini"
            assert "authorization" not in req.headers
            return httpx.Response(first)
        assert "x-goog-api-key" not in req.headers
        if req.url.host == "api.groq.com":
            assert req.headers["authorization"] == "Bearer groq"
            return httpx.Response(second)
        assert req.url.host == "integrate.api.nvidia.com"
        assert req.headers["authorization"] == "Bearer nvidia"
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    pool = default_provider()
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        for p in pool.providers:
            p.client = client
        for _ in range(2):
            assert pool.complete([{"role":"user","content":"test"}], {"type":"object"}) == "{}"
    assert pool.name == "nvidia"
    assert len(calls) == 4


@pytest.mark.parametrize("name", ["groq", "nvidia"])
def test_explicit(monkeypatch, name):
    monkeypatch.setenv("ANALYST_PROVIDER", name)
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated")
    monkeypatch.delenv(name.upper() + "_API_KEY", raising=False)
    provider = default_provider()
    assert provider.name == name
    with pytest.raises(EngineError, match="missing"):
        provider.complete([], {})


def test_no_fallback_for_rejected_request(monkeypatch):
    monkeypatch.setenv("ANALYST_PROVIDER", "auto")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("NVIDIA_API_KEY", "test")
    pool = default_provider()
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(400))) as client:
        for provider in pool.providers:
            provider.client = client
        with pytest.raises(EngineError, match="400"):
            pool.complete([], {})
    assert pool.name == "groq"
