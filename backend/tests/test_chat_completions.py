"""Exercise the configured model through a real HTTP receiver with a synthetic key."""

import json
import threading
import time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from spur.diagnosis import executor, validate_candidate
from spur.model_access import DEFAULT_MODEL, DEFAULT_URL, configured_endpoint
from spur.research.inquiries import calling

from .test_diagnosis import report
from .test_executor import packet
from .test_research import desk, send, snapshot, wait_for_answers


@pytest.fixture
def chat_server(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/should-not-follow")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self.server.gets.append((self.path, self.headers.get("Authorization")))
            self.reply(200, {"data": [{"id": self.server.model, "object": "model"}]})

        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.posts.append((self.path, self.headers.get("Authorization"), data))
            if self.server.status:
                self.reply(self.server.status, self.server.reply)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.delenv("SPUR_MODEL_PROVIDER", raising=False)
        monkeypatch.setenv("SPUR_MODEL_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1/")
        monkeypatch.setenv("SPUR_MODEL_NAME", "fixture-language")
        monkeypatch.setenv("SPUR_MODEL_API_KEY", "private-example")
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        server.posts, server.gets = [], []
        server.model = "fixture-language"
        server.status = 200
        server.reply = {
            "model": server.model, "created": 1760141640, "object": "chat.completion",
            "choices": [{"finish_reason": "stop", "index": 0, "message": {
                "role": "assistant", "content": json.dumps(report("diagnosis")),
                "reasoning_content": "private-reasoning",
            }}], "usage": {"prompt_tokens": 88, "completion_tokens": 27},
        }
        worker = threading.Thread(target=server.serve_forever, args=(0.01,))
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def test_default_destination_uses_only_public_identity(monkeypatch):
    for name in ("SPUR_MODEL_PROVIDER", "SPUR_MODEL_BASE_URL", "SPUR_MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)
    endpoint = configured_endpoint()
    assert endpoint.url == DEFAULT_URL and endpoint.model == DEFAULT_MODEL
    binding = calling.active().binding()
    assert binding["provider"] == "chat-completions/v1" and binding["model"] == endpoint.model
    monkeypatch.setenv("SPUR_MODEL_API_KEY", "private-example")
    assert calling.active().binding() == binding
    monkeypatch.setenv("SPUR_MODEL_BASE_URL", "https://other.invalid/v1")
    assert calling.active().binding()["digest"] != binding["digest"]


def test_authenticated_bounded_diagnosis_and_offline_reconstruction(chat_server):
    api = executor.default_executor()
    caps = api.capabilities()
    assert caps.eligible and caps.tools == () and caps.max_requests == 1 and not caps.auto_retry
    assert chat_server.gets == [("/v1/models", "Bearer private-example")]
    result = api.dispatch("one", packet())
    assert result.requests == 1 and result.outcome == "completed"
    assert validate_candidate(packet(), result.content) == report("diagnosis")
    (path, header, data), = chat_server.posts
    assert (path, header) == ("/v1/chat/completions", "Bearer private-example")
    body = json.loads(data)
    assert result.native["requestSha256"] == executor.request_digest(packet()) == sha256(data).hexdigest()
    assert result.native["eval_count"] == 27 and result.native["prompt_eval_count"] == 88
    assert result.native["model"] == body["model"] == chat_server.model
    assert not body["stream"] and body["temperature"] == 0 and "tools" not in body
    assert body["messages"][1] == {"role": "user", "content": packet().content()}
    assert body["response_format"]["json_schema"]["schema"]["type"] == "object"
    assert "private-example" not in str((caps, result, body))
    assert "private-reasoning" not in str((result, result.content))
    assert len(chat_server.gets) == 1


@pytest.mark.parametrize(("code", "outcome"), [
    (None, "unknown"), (307, "unknown"), (401, "rejected"), (503, "unknown"),
])
def test_never_retry_or_forward_credentials(chat_server, code, outcome):
    chat_server.status = code
    result = executor.default_executor().discuss("once", [{"role": "user", "content": "hi"}], None)
    assert result.requests == 1 and result.outcome == outcome and result.content is None
    assert len(chat_server.posts) == 1 and "private-example" not in str(result)


def test_no_key_or_wrong_model_never_falls_back(chat_server, monkeypatch):
    chat_server.model = "different"
    assert executor.default_executor().capabilities() is None
    monkeypatch.setenv("SPUR_MODEL_API_KEY", "")
    api = executor.default_executor()
    assert api.capabilities() is None
    assert api.dispatch("missing", packet()).requests == 0
    assert len(chat_server.gets) == 1 and not chat_server.posts


@pytest.mark.parametrize("fault", ["length", "model", "duplicate", "tool", "role", "created"])
def test_invalid_response_is_not_an_answer(chat_server, fault):
    choice = chat_server.reply["choices"][0]
    if fault == "length":
        choice["finish_reason"] = "length"
    elif fault == "duplicate":
        chat_server.reply["choices"].append(choice)
    elif fault == "tool":
        choice["message"]["tool_calls"] = [{"id": "bad"}]
    elif fault == "role":
        choice["message"]["role"] = "system"
    else:
        chat_server.reply[fault] = "wrong"
    result = executor.default_executor().dispatch("one", packet())
    assert result.outcome == "invalid" and result.requests == 1 and result.content is None


def test_functions_keep_single_call_and_round_trip_id(chat_server):
    chat_server.reply["choices"][0].update(finish_reason="tool_calls", message={
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "call-b", "type": "function",
                        "function": {"name": "report", "arguments": '{"result":"ok"}'}}],
    })
    prior = {"id": "call-a", "type": "function", "function": {"name": "show", "arguments": {"from": 1}}}
    request = calling.TurnRequest(
        [{"role": "system", "content": "only one"}, {"role": "user", "content": json.dumps({
            "history": [{"observation": {"row": "value"}}],
        })}],
        {"required": ["move"], "properties": {"move": {"anyOf": [{"properties": {
            "action": {"const": "report"}, "result": {"type": "string"},
        }}]}}}, "functions", prior,
    )
    result = calling.active().request("test", request)
    assert json.loads(result.content) == {"move": {"action": "report", "result": "ok"}}
    assert result.native["functionCall"] == {"id": "call-b", "name": "report"}
    body = json.loads(chat_server.posts[0][2])
    assert body["tool_choice"] == "required" and body["parallel_tool_calls"] is False
    assistant, tool = body["messages"][-2:]
    assert tool["tool_call_id"] == assistant["tool_calls"][0]["id"] == "call-a"
    assert "tool_name" not in tool
    assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {"from": 1}
    assert prior["function"]["arguments"] == {"from": 1}


def test_network_approval_binds_receiver_and_survives_offline_publication(client, db, chat_server, monkeypatch):
    from spur.acceptance.service import accept_next
    from .test_dispatch import checked
    from .test_workbench import approval

    receipt, task = checked(client, db)
    url = receipt["statusUrl"]
    destination = task["diagnosisModel"]
    assert destination["model"] == chat_server.model
    assert destination["modelUrl"] == configured_endpoint().url
    assert "private-example" not in str(task)
    approved = approval(task) | {"consent": "one_model_request", "modelBinding": destination["modelBinding"]}
    for bad in (approval(task), approved | {"modelBinding": "0" * 64}, approved | {"consent": "one_local_request"}):
        assert client.post(url + "/diagnosis", json=bad).status_code == 409
    assert not chat_server.gets and not chat_server.posts
    reply = report("diagnosis")
    reply["findings"][0]["citation"]["rev"] = task["inputs"]["log"]
    chat_server.reply["choices"][0]["message"]["content"] = json.dumps(reply)
    assert client.post(url + "/diagnosis", json=approved).status_code == 202
    for _ in range(100):
        after = client.get(url).json()
        if after["state"] == "Review":
            break
        time.sleep(0.03)
    assert after["diagnosisTrace"]["model"] == chat_server.model and after["state"] == "Review"
    monkeypatch.setenv("SPUR_MODEL_API_KEY", "")
    monkeypatch.setenv("SPUR_MODEL_PROVIDER", "ollama")
    assert client.get(url).json()["diagnosisTrace"] == after["diagnosisTrace"]
    monkeypatch.delenv("SPUR_MODEL_PROVIDER")
    assert accept_next(db) and len(chat_server.posts) == len(chat_server.gets) == 1
    monkeypatch.setenv("SPUR_MODEL_PROVIDER", "ollama")
    finished = client.get(url).json()
    assert finished["report"]["judgment"]["model"] == chat_server.model
    assert finished["report"]["judgment"]["executor"] == "chat-completions/v1"
    assert "diagnosisTrace" not in finished
    assert "private-example" not in str(finished)


def test_discussion_never_retitles_old_answers_or_transmits_credentials(desk, chat_server, monkeypatch):
    board = snapshot(desk)
    assert board["model"] == chat_server.model
    assert send(desk).status_code == 409
    assert send(desk, modelBinding="f" * 64).status_code == 409
    assert not chat_server.posts
    chat_server.reply["choices"][0]["message"]["content"] = "应先核对原始清单。"
    assert send(desk, modelBinding=board["modelBinding"]).status_code in (200, 202)
    answer = wait_for_answers(desk)[0]["answers"][0]
    assert answer["text"] == "应先核对原始清单。" and answer["model"] == chat_server.model
    monkeypatch.setenv("SPUR_MODEL_PROVIDER", "ollama")
    board = snapshot(desk)
    assert board["model"] != chat_server.model and board["messages"][0]["answers"][0] == answer
    assert "private-example" not in str(board)
    assert len(chat_server.posts) == 1


def test_automatic_discussion_history_stays_with_its_destination(desk, chat_server, monkeypatch):
    def ask(text, reply, number, **options):
        chat_server.reply["choices"][0]["message"]["content"] = reply
        assert send(desk, text=text, modelBinding=snapshot(desk)["modelBinding"], **options).status_code == 202
        current = wait_for_answers(desk, number)[-1]
        assert current["answers"][0]["text"] == reply
        payload = json.loads(chat_server.posts[-1][2])
        return current["id"], json.loads(payload["messages"][1]["content"])

    first, _ = ask("询问甲", "甲服务的答复", 1)
    monkeypatch.setenv("SPUR_MODEL_BASE_URL", configured_endpoint().url + "/different")
    _, after = ask("询问乙", "乙服务的答复", 2)
    assert not after["同一讨论的近期发言"]
    _, later = ask("询问丙", "收到引用", 3, replyTo=first)
    assert [row["text"] for row in later["同一讨论的近期发言"]] == ["询问乙", "乙服务的答复"]
    assert later["引用的答复"][0]["text"] == "甲服务的答复" and "询问甲" not in str(later)
    assert len(snapshot(desk)["messages"]) == 3


def test_pending_work_cannot_follow_a_model_or_destination_change(desk, db, chat_server, monkeypatch):
    from spur.research.inquiries.worker import run_inquiry_once
    from .test_inquiries import new_study, order, state, submit

    study = new_study(desk)
    command = order(consent="team_goals_v3")
    submit(desk, study, command, status=409)
    current = snapshot(desk, study)["modelBinding"]
    submit(desk, study, command | {"modelBinding": current})
    monkeypatch.setenv("SPUR_MODEL_BASE_URL", configured_endpoint().url + "/other")
    assert run_inquiry_once(db)
    result = state(desk, study)
    assert result["state"] == "withheld" and not chat_server.posts
    assert result["turns"][0]["requests"] == 0 and result["modelDigest"] == current


@pytest.mark.parametrize("calling_mode", ["structured", "functions"])
def test_work_and_review_share_one_contract_with_a_network_receiver(desk, db, chat_server, calling_mode):
    from spur.research.inquiries.worker import run_inquiry_once
    from .test_goals import answer, assess, opening
    from .test_inquiries import new_study, order, state, submit

    study = new_study(desk, "计时表有几个批次？")
    command = order(consent="team_goals_v3", calling=calling_mode, modelBinding=snapshot(desk, study)["modelBinding"])
    submit(desk, study, command)
    for i, result in enumerate((opening(), answer("计时表包含两个批次。", "E1"),
                                assess(("met", "已核实。", ["E1"])))):
        choice = chat_server.reply["choices"][0]
        if calling_mode == "functions":
            fields = dict(result["move"])
            name = fields.pop("action")
            if name == "call":
                fields.update(fields.pop("query"))
                name = fields.pop("tool")
            if "plan" in result:
                fields["plan"] = result["plan"]
            choice.update(finish_reason="tool_calls", message={
                "role": "assistant", "content": None, "tool_calls": [{
                    "id": f"call-{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(fields)},
                }],
            })
        else:
            choice["message"]["content"] = json.dumps(result)
        assert run_inquiry_once(db)
    run = state(desk, study)
    assert run["state"] == "completed" and len(run["turns"]) == len(chat_server.posts) == 3
    assert run["model"] == chat_server.model and run["modelUrl"] == configured_endpoint().url
    assert "private-example" not in str(run) and "private-reasoning" not in str(run)
    last = json.loads(chat_server.posts[-1][2])
    assert len(last["messages"]) == 2
    if calling_mode == "functions":
        assert [t["function"]["name"] for t in last["tools"]] == ["assess"]
    else:
        assert "tools" not in last and "json_schema" in last["response_format"]
    assert not run_inquiry_once(db)
