"""The language model client against a real local server that speaks the chat completions format."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from pydantic import SecretStr

from replicalab.core.config import get_settings
from replicalab.core.errors import Unavailable
from replicalab.providers import llm
from replicalab.providers.llm import ChatCompletions


def configure(monkeypatch, **changes):
    values = {"llm_model": "local-model", "llm_api_key": SecretStr("test-key"), **changes}
    settings = get_settings().model_copy(update=values)
    monkeypatch.setattr(llm, "get_settings", lambda: settings)


@pytest.fixture
def server(monkeypatch):
    state = {"status": 200, "body": {}, "delay": 0.0, "seen": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            state["seen"].append((self.path, dict(self.headers), json.loads(self.rfile.read(size))))
            time.sleep(state["delay"])
            body = state["body"]
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(state["status"])
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    web.handle_error = lambda *_: None  # The timeout test hangs up while the server writes.
    threading.Thread(target=web.serve_forever, daemon=True).start()
    configure(monkeypatch, llm_base_url=f"http://127.0.0.1:{web.server_port}/v1/")
    yield state
    web.shutdown()


def answer(content, **usage):
    return {
        "model": "local-model-2",
        "choices": [{"message": {"content": content}}],
        "usage": usage,
    }


def test_request_and_usage(server):
    server["body"] = answer(
        '{"fields": []}', prompt_tokens=120, completion_tokens=8, cost=0.0004,
        prompt_tokens_details={"cached_tokens": 100},
    )  # fmt: skip
    done = ChatCompletions(httpx.Client(timeout=5)).complete_json("rules", "text", 500)
    path, headers, body = server["seen"][0]
    assert path == "/v1/chat/completions"
    assert headers["Authorization"] == "Bearer test-key"
    assert body["temperature"] == 0 and body["max_tokens"] == 500
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert done.data == {"fields": []}
    assert (done.provider, done.model) == ("127.0.0.1", "local-model-2")
    assert (done.input_tokens, done.output_tokens, done.cached_tokens) == (120, 8, 100)
    assert done.reported_cost == 0.0004


def test_missing_usage_is_zero_and_cost_stays_unknown(server):
    server["body"] = {"choices": [{"message": {"content": "{}"}}]}
    done = ChatCompletions(httpx.Client(timeout=5)).complete_json("a", "b")
    assert (done.input_tokens, done.output_tokens, done.reported_cost) == (0, 0, None)


@pytest.mark.parametrize("body", [
    answer("not json"), answer("[1, 2]"), answer(None), {"choices": []}, {"error": "x"}, b"<html>",
])  # fmt: skip
def test_unusable_answers(server, body):
    server["body"] = body
    with pytest.raises(Unavailable) as err:
        ChatCompletions(httpx.Client(timeout=5)).complete_json("a", "b")
    assert err.value.code == "invalid_output"


def test_errors_timeouts_and_missing_configuration(server, monkeypatch):
    server["status"] = 429
    with pytest.raises(Unavailable, match="429"):
        ChatCompletions(httpx.Client(timeout=5)).complete_json("a", "b")

    server.update(status=200, delay=1.0)
    with pytest.raises(Unavailable) as err:
        ChatCompletions(httpx.Client(timeout=0.2)).complete_json("a", "b")
    assert err.value.code == "timeout"

    configure(monkeypatch, llm_base_url="http://127.0.0.1:1")
    with pytest.raises(Unavailable) as err:
        ChatCompletions(httpx.Client(timeout=2)).complete_json("a", "b")
    assert err.value.code == "network"

    configure(monkeypatch, llm_model="")
    with pytest.raises(Unavailable) as err:
        ChatCompletions()
    assert err.value.code == "not_configured"
