"""OpenAI-compatible chat transport. A model proposes content; no tool executes here."""

import http.client
import json
from datetime import UTC, datetime
from functools import cached_property
from hashlib import sha256
from urllib.parse import urlsplit

from spur.diagnosis import TaskPacket, _unique
from spur.diagnosis.executor import INSTRUCTIONS, TIMEOUT, Capabilities, Receipt, diagnosis_schema
from spur.model_access import CHAT_PROVIDER, Endpoint


def _wire_message(message):
    if message["role"] == "tool":
        return {k: message[k] for k in ("role", "tool_call_id", "content")}
    if not message.get("tool_calls"):
        return message
    calls = []
    for call in message["tool_calls"]:
        fn = call["function"]
        args = json.dumps(fn["arguments"], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        calls.append(call | {"function": fn | {"arguments": args}})
    return message | {"tool_calls": calls}


class ChatCompletionsExecutor:
    def __init__(self, endpoint: Endpoint):
        self.endpoint = endpoint
        self.url = urlsplit(endpoint.url)

    def _connection(self, timeout):
        client = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        return client(self.url.hostname, self.url.port, timeout=timeout)

    def capabilities(self):
        return self._probe

    @cached_property
    def _probe(self):
        key = self.endpoint.key()
        if not key:
            return None
        connection = self._connection(5)
        try:
            connection.request("GET", self.url.path + "/models", headers={"Authorization": "Bearer " + key})
            response = connection.getresponse()
            if response.status == 200:
                entries = json.loads(response.read(1024 * 1024), object_pairs_hook=_unique)["data"]
                if isinstance(entries, list) and any(isinstance(m, dict) and m.get("id") == self.endpoint.model
                                                     for m in entries):
                    return Capabilities(CHAT_PROVIDER, "v1", self.endpoint.model, self.endpoint.digest, (), 1, False)
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, RecursionError):
            pass
        finally:
            connection.close()
        return None

    def body(self, messages, *, schema=None, tools=None, temperature=0, limit=1350):
        payload = {
            "model": self.endpoint.model, "stream": False, "messages": [_wire_message(m) for m in messages],
            "temperature": temperature, "max_tokens": limit,
        }
        if schema:
            payload["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema},
            }
        if tools:
            payload.update(tools=tools, tool_choice="required", parallel_tool_calls=False)
        return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()

    def diagnosis_body(self, packet: TaskPacket):
        return self.body([
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": packet.content()},
        ], schema=diagnosis_schema(packet), limit=6144)

    def dispatch(self, operation_id, packet):
        return self._send(operation_id, self.diagnosis_body(packet))

    def discuss(self, operation_id, messages, schema, *, temperature=0.25):
        body = self.body(messages, schema=schema, temperature=temperature, limit=1350 if schema else 640)
        return self._send(operation_id, body)

    def functions(self, operation_id, messages, tools, decode):
        return self._send(operation_id, self.body(messages, tools=tools), decode=decode)

    def _send(self, operation, body, *, decode=None):
        native = {"requestSha256": sha256(body).hexdigest()}
        key = self.endpoint.key()
        if not key:
            return Receipt(operation, "rejected", 0, native)
        connection = self._connection(TIMEOUT)
        requests = 0
        try:
            connection.connect()
            # A partial write or a lost response must never become permission to resend.
            requests = None
            connection.request("POST", self.url.path + "/chat/completions", body,
                               {"Content-Type": "application/json", "Authorization": "Bearer " + key})
            requests = 1
            response = connection.getresponse()
            native["httpStatus"] = response.status
            if response.status != 200:
                outcome = "rejected" if 400 <= response.status < 500 else "unknown"
                return Receipt(operation, outcome, requests, native)
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                return Receipt(operation, "invalid", requests, native)
        except (OSError, http.client.HTTPException):
            return Receipt(operation, "unknown" if requests != 0 else "rejected", requests, native)
        finally:
            connection.close()
        native["responseSha256"] = sha256(raw).hexdigest()
        try:
            reply = json.loads(raw.decode(), object_pairs_hook=_unique)
            if (reply["model"] != self.endpoint.model or type(reply["created"]) is not int
                    or reply["created"] <= 0 or not isinstance(reply["choices"], list)):
                raise ValueError("source")
            choice, = reply["choices"]
            message, finish = choice["message"], choice["finish_reason"]
            if message["role"] != "assistant" or message.get("refusal"):
                raise ValueError("no_final_message")
            native.update(model=reply["model"], created_at=datetime.fromtimestamp(reply["created"], UTC).isoformat(),
                          done=True, done_reason=finish if finish in ("stop", "length", "tool_calls") else "other")
            for key, name in (("prompt_tokens", "prompt_eval_count"), ("completion_tokens", "eval_count")):
                usage = reply.get("usage")
                if isinstance(usage, dict) and type(usage.get(key)) is int and usage[key] >= 0:
                    native[name] = usage[key]
            if decode is not None and finish in ("stop", "tool_calls"):
                content = decode(message, native)
            elif (decode is None and finish == "stop" and not message.get("tool_calls")
                  and isinstance(message["content"], str) and message["content"].strip()):
                content = message["content"]
            else:
                raise ValueError("no_final_message")
        except (KeyError, TypeError, ValueError, RecursionError, OverflowError, OSError):
            return Receipt(operation, "invalid", requests, native)
        return Receipt(operation, "completed", requests, native, content)
