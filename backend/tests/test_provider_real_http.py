"""The OpenAI-compatible provider over a real local HTTP server (no mocks in the transport)."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from analyst_engine.analysis.providers import OpenAICompatibleProvider
from analyst_engine.errors import EngineError

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
SCHEMA = {"type": "object"}


class Server:
    def __init__(self, script):
        self.script, self.calls, self.headers = list(script), 0, []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("content-length", 0))
                self.rfile.read(length)
                owner.headers.append(dict(self.headers))
                step = owner.script[min(owner.calls, len(owner.script) - 1)]
                owner.calls += 1
                if step.get("sleep"):
                    time.sleep(step["sleep"])
                body = step.get("body", b"")
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                try:
                    self.send_response(step.get("status", 200))
                    for key, value in step.get("headers", {}).items():
                        self.send_header(key, value)
                    self.send_header("content-length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://localhost:{self.httpd.server_port}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


OK = {
    "status": 200,
    "body": {"choices": [{"message": {"content": '{"ok": true}'}}], "usage": {"total_tokens": 20}},
}


@pytest.fixture
def serve(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")
    servers = []

    def start(script):
        server = Server(script)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def provider(server, **kw):
    kw.setdefault("sleeper", lambda s: None)
    return OpenAICompatibleProvider(base_url=server.url, **kw)


def test_success_sends_bearer_key_once(serve):
    server = serve([OK])
    assert provider(server).complete(MESSAGES, SCHEMA) == '{"ok": true}'
    assert server.calls == 1
    assert server.headers[0]["Authorization"] == "Bearer sk-secret-value"


def test_rate_limit_then_success_retries(serve):
    server = serve([{"status": 429}, {"status": 503}, OK])
    assert provider(server, retries=2).complete(MESSAGES, SCHEMA) == '{"ok": true}'
    assert server.calls == 3


def test_rate_limit_forever_gives_up_without_echo(serve):
    server = serve([{"status": 429, "body": b"key sk-secret-value is over quota"}])
    with pytest.raises(EngineError) as caught:
        provider(server, retries=1).complete(MESSAGES, SCHEMA)
    assert server.calls == 2
    assert "sk-secret-value" not in str(caught.value)


def test_server_error_does_not_leak_body(serve):
    server = serve([{"status": 500, "body": b"traceback with sk-secret-value"}])
    with pytest.raises(EngineError) as caught:
        provider(server).complete(MESSAGES, SCHEMA)
    assert "500" in str(caught.value) and "sk-secret-value" not in str(caught.value)
    assert server.calls == 1


def test_slow_provider_times_out_cleanly(serve):
    server = serve([{"sleep": 3, "body": OK["body"]}])
    start = time.monotonic()
    with pytest.raises(EngineError, match="timed out|timeout"):
        provider(server, timeout=0.5, retries=0).complete(MESSAGES, SCHEMA)
    assert time.monotonic() - start < 2.5


@pytest.mark.parametrize(
    "body",
    [b"not json", b"{}", b'{"choices": []}', b'{"choices": [{"message": {}}]}', b"[1,2,3]"],
)
def test_malformed_responses_are_refused_or_empty(serve, body):
    server = serve([{"status": 200, "body": body}])
    try:
        result = provider(server).complete(MESSAGES, SCHEMA)
    except EngineError as exc:
        assert "sk-secret-value" not in str(exc)
    else:
        assert (
            result == ""
        )  # an empty message is passed on and rejected by the caller's schema check


def test_redirect_is_not_followed_and_key_not_forwarded(serve):
    other = serve([OK])
    server = serve([{"status": 307, "headers": {"Location": other.url + "/chat/completions"}}])
    with pytest.raises(EngineError, match="307"):
        provider(server).complete(MESSAGES, SCHEMA)
    assert other.calls == 0


def test_provider_that_overspends_tokens_is_stopped(serve):
    big = {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 10_000_000}}
    server = serve([{"status": 200, "body": big}])
    with pytest.raises(EngineError, match="allowance"):
        provider(server).complete(MESSAGES, SCHEMA)


def test_connection_refused_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")
    p = OpenAICompatibleProvider(base_url="http://localhost:9/v1", sleeper=lambda s: None)
    with pytest.raises(EngineError, match="network"):
        p.complete(MESSAGES, SCHEMA)


def test_gemini_non_object_json_is_refused_cleanly(monkeypatch):
    import httpx

    from analyst_engine.analysis.providers import GeminiProvider

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[1, 2, 3]))
    p = GeminiProvider(client=httpx.Client(transport=transport), sleeper=lambda s: None)
    with pytest.raises(EngineError, match="incomplete or invalid"):
        p.complete(MESSAGES, SCHEMA)
