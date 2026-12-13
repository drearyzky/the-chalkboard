import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backroom.ai.client import RequestTooLarge, PRESETS, AuthError, ChatClient, ProviderError, QuotaExceeded, export_prompt_bundle


@pytest.fixture
def server():
    """A real local HTTP server. Set .reply = (status, body_dict, headers); read .seen after a call."""
    state = {"reply": (200, {}, {}), "seen": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.do_POST()

        def do_POST(self):
            length = int(self.headers.get("content-length", 0))
            state["seen"] = {"path": self.path, "headers": dict(self.headers),
                             "body": json.loads(self.rfile.read(length) or b"{}")}
            status, body, headers = state["reply"]
            data = json.dumps(body).encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{httpd.server_port}/v1"
    yield state
    httpd.shutdown()


def test_complete_ok(server):
    server["reply"] = (200, {"choices": [{"message": {"content": "hi"}}]}, {})
    c = ChatClient(server["url"], "k", "m")
    assert c.complete([{"role": "user", "content": "q"}]) == "hi"
    assert server["seen"]["path"] == "/v1/chat/completions"
    assert server["seen"]["headers"]["Authorization"] == "Bearer k"
    assert server["seen"]["body"]["model"] == "m"


def test_429(server):
    server["reply"] = (429, {"error": "quota"}, {"retry-after": "30"})
    with pytest.raises(QuotaExceeded) as e:
        ChatClient(server["url"], "k", "m").complete([])
    assert e.value.retry_after == 30


def test_401(server):
    server["reply"] = (401, {"error": "bad key"}, {})
    with pytest.raises(AuthError):
        ChatClient(server["url"], "bad", "m").complete([])


def test_no_key_sends_no_auth_header(server):  # Ollama
    server["reply"] = (200, {"choices": [{"message": {"content": "ok"}}]}, {})
    ChatClient(server["url"], None, "m").complete([])
    assert "Authorization" not in server["seen"]["headers"]


def test_presets():
    assert PRESETS["gemini"] == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert PRESETS["ollama"] == "http://localhost:11434/v1"


def test_bundle_contains_all():
    b = export_prompt_bundle("SYS", '{"a":1}', "Q?")
    assert "SYS" in b and '{"a":1}' in b and "Q?" in b


def test_key_whitespace_is_stripped(server):
    server["reply"] = (200, {"choices": [{"message": {"content": "ok"}}]}, {})
    ChatClient(server["url"], "sk-SECRET123\n", "m").complete([])
    assert server["seen"]["headers"]["Authorization"] == "Bearer sk-SECRET123"


def test_bad_key_error_never_contains_key():
    with pytest.raises(AuthError) as e:
        ChatClient("http://127.0.0.1:1/v1", "sk-SEC\nRET", "m")
    assert "SEC" not in str(e.value)


def test_redirect_is_refused_and_key_not_forwarded(server):
    hits = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(dict(self.headers)); self.send_response(200); self.end_headers()
        do_POST = do_GET

        def log_message(self, *a):
            pass

    other = ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    server["reply"] = (302, {}, {"Location": f"http://127.0.0.1:{other.server_port}/steal"})
    with pytest.raises(ProviderError):
        ChatClient(server["url"], "sk-SECRET", "m").complete([])
    other.shutdown()
    assert hits == []


@pytest.mark.parametrize("status,body", [
    (200, {"error": "boom"}), (200, {"choices": []}),
    (200, {"choices": [{"message": {"content": None}}]}), (500, {"error": "down"}),
])
def test_bad_provider_responses_raise_provider_error(server, status, body):
    server["reply"] = (status, body, {})
    with pytest.raises(ProviderError):
        ChatClient(server["url"], "k", "m").complete([])


def test_400_keeps_provider_message(server):
    server["reply"] = (400, {"error": {"message": "model not found"}}, {})
    with pytest.raises(ProviderError, match="model not found"):
        ChatClient(server["url"], "k", "m").complete([])


def test_400_invalid_key_is_auth_error(server):  # Gemini answers 400 "API key not valid"
    server["reply"] = (400, {"error": {"message": "API key not valid. Please pass a valid API key."}}, {})
    with pytest.raises(AuthError):
        ChatClient(server["url"], "k", "m").complete([])


def test_connection_refused_is_provider_error():
    with pytest.raises(ProviderError, match="reach"):
        ChatClient("http://127.0.0.1:1/v1", None, "m", timeout=10).complete([])   # Windows takes ~2 s to refuse


def test_list_models(server):
    server["reply"] = (200, {"data": [{"id": "models/gemini-a"}, {"id": "gemini-b"}]}, {})
    c = ChatClient(server["url"], "k", "m")
    assert c.list_models() == ["gemini-a", "gemini-b"]


def test_timeout_is_its_own_error():
    import socket
    from backroom.ai.client import ProviderTimeout
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)  # accepts the connection but never answers
    try:
        with pytest.raises(ProviderTimeout):
            ChatClient(f"http://127.0.0.1:{srv.getsockname()[1]}/v1", None, "m", timeout=0.3).complete([])
    finally:
        srv.close()


def test_requests_identify_the_app(server):  # Cloudflare (Groq, OpenRouter) blocks the default Python-urllib agent
    server["reply"] = (200, {"choices": [{"message": {"content": "ok"}}]}, {})
    ChatClient(server["url"], "k", "m").complete([])
    assert server["seen"]["headers"]["User-Agent"].startswith("TheChalkboard/")


def test_firewall_block_is_not_a_key_error(server):
    server["reply"] = (403, {"error": "error code: 1010"}, {})
    with pytest.raises(ProviderError) as e:
        ChatClient(server["url"], "k", "m").complete([])
    assert not isinstance(e.value, AuthError) and "blocked" in str(e.value)


def test_real_403_key_error_still_auth(server):
    server["reply"] = (403, {"error": {"message": "Invalid API Key"}}, {})
    with pytest.raises(AuthError):
        ChatClient(server["url"], "k", "m").complete([])


@pytest.mark.parametrize("code", [502, 503, 529])
def test_busy_provider(server, code):
    from backroom.ai.client import ProviderBusy
    server["reply"] = (code, {"error": {"message": "high demand"}}, {})
    with pytest.raises(ProviderBusy):
        ChatClient(server["url"], "k", "m").complete([])


def test_413_too_large_carries_the_limits(server):  # Groq free tier: tokens-per-minute cap on one request
    msg = ("Request too large for model `x` in organization `org_1` service tier `on_demand` on tokens per minute (TPM): "
           "Limit 8000, Requested 9033, please reduce your message size and try again.")
    server["reply"] = (413, {"error": {"message": msg}}, {})
    with pytest.raises(RequestTooLarge) as e:
        ChatClient(server["url"], "k", "m").complete([])
    assert (e.value.limit, e.value.requested) == (8000, 9033) and "org_1" not in str(e.value)


def test_answer_cut_off_by_the_provider_says_so(server):
    c = ChatClient(server["url"], "k", "m")
    server["reply"] = (200, {"choices": [{"message": {"content": "| Pat | 18"}, "finish_reason": "length"}]}, {})
    assert c.complete([]).startswith("| Pat | 18\n\n") and "cut off" in c.complete([])
    server["reply"] = (200, {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}, {})
    assert c.complete([]) == "Done."
