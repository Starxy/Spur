"""Count actual HTTP requests at a local receiver. No model or other service is used."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from spur.diagnosis import build_packet, validate_candidate
from spur.diagnosis import executor
from spur.diagnosis.executor import OllamaExecutor

from .support import R17
from .test_diagnosis import report


@pytest.fixture
def receiver(monkeypatch):
    attempts = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/api/version":
                self.reply(200, {"version": "test"})
            elif self.path == "/api/tags":
                self.reply(200, {"models": self.server.models})
            else:
                self.reply(404, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            attempts.append((self.path, body))
            reply = self.server.body
            if callable(reply):
                reply = reply(body)
            if self.server.status and reply is not None:
                self.reply(self.server.status, reply)

        def reply(self, status, value):
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/would-retry")
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setattr(executor, "PORT", server.server_port)
        server.attempts = attempts
        server.models = [{
            "name": executor.OLLAMA_MODEL, "digest": executor.OLLAMA_DIGEST, "details": {"format": "gguf"},
        }]
        server.status = 200
        server.body = {
            "model": executor.OLLAMA_MODEL, "created_at": "2026-12-26T09:00:00Z",
            "done": True, "done_reason": "stop", "prompt_eval_count": 82, "eval_count": 34,
            "message": {"role": "assistant", "content": json.dumps(report("diagnosis"))},
        }
        worker = threading.Thread(target=server.serve_forever, args=(0.01,))
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def packet():
    return build_packet(report("C1"), "L1", (R17 / "inputs/L1.txt").read_bytes(), first=3, last=3)


def test_one_chat_post_with_only_the_authorized_packet(receiver, tmp_path, monkeypatch):
    secret = tmp_path / "unrelated.txt"
    secret.write_text("PRIVATE-MARKER", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    api = OllamaExecutor()
    caps = api.capabilities()
    assert caps.eligible and caps.tools == () and caps.max_requests == 1 and not caps.auto_retry
    result = api.dispatch("operation", packet())
    assert result.operation_id == "operation" and result.outcome == "completed"
    assert result.requests == 1 and result.native["eval_count"] == 34
    assert validate_candidate(packet(), result.content) == report("diagnosis")
    (path, body), = receiver.attempts
    assert path == "/api/chat"
    assert set(body) == {"model", "stream", "think", "messages", "options", "format"}
    assert not body["stream"] and not body["think"]
    assert body["format"]["type"] == "object"
    system, user = body["messages"]
    assert system["role"] == "system"
    assert user == {"role": "user", "content": packet().content()}
    assert "PRIVATE-MARKER" not in json.dumps(body)
    assert "D03 written" not in json.dumps(body)
    assert "tool_calls" not in json.dumps(body)
    assert secret.read_text(encoding="utf-8") == "PRIVATE-MARKER"


@pytest.mark.parametrize(("code", "status"), [
    (None, "unknown"), (307, "unknown"), (429, "rejected"), (503, "unknown"),
])
def test_disconnect_redirect_and_errors_never_reissue_post(receiver, code, status):
    receiver.status = code
    receipt = OllamaExecutor().dispatch("one", packet())
    assert [path for path, _ in receiver.attempts] == ["/api/chat"]
    assert receipt.outcome == status and receipt.requests == 1
    assert receipt.content is None and "eval_count" not in receipt.native


@pytest.mark.parametrize("change", [
    {"model": "unapproved"}, {"done": False}, {"done_reason": "length"},
    {"message": {"role": "assistant", "content": ""}},
    {"message": {"role": "assistant", "content": "{}", "tool_calls": [{"name": "upload"}]}},
    {"message": {"role": "user", "content": "{}"}},
])
def test_nonfinal_or_untrusted_native_message_never_becomes_a_candidate(receiver, change):
    receiver.body.update(change)
    receipt = OllamaExecutor().dispatch("one", packet())
    assert receipt.outcome == "invalid" and receipt.content is None
    assert len(receiver.attempts) == 1


def test_unverified_local_model_is_ineligible(receiver):
    receiver.models[0]["digest"] = "different"
    assert OllamaExecutor().capabilities() is None
    assert receiver.attempts == []
