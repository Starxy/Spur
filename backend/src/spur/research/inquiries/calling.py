"""Two wire formats for one action contract. No provider has access to the tool executor."""

import json
import re
from dataclasses import dataclass
from typing import Protocol

from spur.api.payloads import unique_fields
from spur.diagnosis.executor import Receipt, default_executor
from spur.errors import Failure
from spur.model_access import binding

CONTROL = {
    "assess": "逐项对照任务与证据，说明还有哪些要求未满足。",
    "delegate": "交给一名成员可独立回答的问题，保留判断条件。",
    "answer": "直接交付实际结果、出处和局限，不把结果留到下一步。",
    "partial": "无法交齐成果时提交部分结果，说明未完成的内容和原因。",
    "needs_input": "独立工作已经做完，请求研究者补充必要输入。",
    "report": "将当前发现、限制和依据交回负责人。",
}


@dataclass(frozen=True)
class TurnRequest:
    messages: list[dict]
    schema: dict
    calling: str
    previous_call: dict | None = None

    def functions(self, context):
        """Compile the actual request schema. A second hand-maintained menu can drift."""
        opening = {k: v for k, v in self.schema["properties"].items() if k != "move"}
        result = []
        for variant in self.schema["properties"]["move"]["anyOf"]:
            props = variant["properties"]
            if "query" in props:
                choices = []
                for query in props["query"]["anyOf"]:
                    fields = query["properties"].copy()
                    name = fields.pop("tool")["const"]
                    choices.append((name, context["tools"][name], {"why": props["why"], **fields}))
            else:
                action = props["action"]
                allowed = action["enum"] if "enum" in action else [action["const"]]
                choices = [(name, CONTROL[name], {k: v for k, v in props.items() if k != "action"})
                           for name in allowed]
            for name, description, fields in choices:
                fields = {**opening, **fields}
                parameters = {"type": "object", "properties": fields, "additionalProperties": False,
                              "required": [k for k in fields if k not in opening or k in self.schema["required"]]}
                result.append({"type": "function", "function": {
                    "name": name, "description": description, "parameters": parameters,
                }})
        return result

    def function_request(self):
        context = json.loads(self.messages[1]["content"])
        tools = self.functions(context)
        system = self.messages[0]["content"] + "\n本次只调用一个已列出的函数。文字结果也用当前允许的函数提交。"
        history = context.get("history", [])
        exchange = []
        if self.previous_call and history and "observation" in history[-1]:
            item = history.pop()
            previous = self.previous_call
            exchange = [
                {"role": "assistant", "content": "", "tool_calls": [previous]},
                {"role": "tool", "tool_call_id": previous["id"], "tool_name": previous["function"]["name"],
                 "content": json.dumps(item["observation"], ensure_ascii=False, separators=(",", ":"))},
            ]
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False, separators=(",", ":"))}]
        return messages + exchange, tools


def as_function(turn):
    receipt = (turn.receipt or {}).get("functionCall")
    if not receipt or not turn.observation:
        return None
    parameters = turn.observation["query"].copy()
    name = parameters.pop("tool")
    parameters["why"] = turn.answer["move"]["why"]
    for key in ("plan", "deliverables"):
        if key in turn.answer:
            parameters[key] = turn.answer[key]
    return {"type": "function", "id": receipt["id"], "function": {"name": name, "arguments": parameters}}


def decode_call(message, operation, advertised, native):
    """Normalize a single function invocation. Never take the first of a batch or salvage text."""
    calls = message.get("tool_calls")
    issue = ("每次只提交一次函数调用，不要同时调用多个函数。" if calls
             else "没有收到函数调用，文字答复也要使用本轮的函数提交。")
    try:
        if not isinstance(calls, list) or len(calls) != 1:
            raise ValueError
        issue = "请选择本轮列出的函数名。"
        call = calls[0]
        function = call["function"]
        name = function["name"]
        call_id = call.get("id") or operation
        if (call.get("type", "function") != "function" or name not in advertised
                or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id)):
            raise ValueError
        issue = "请按该函数定义提供参数对象，不另加 action、tool 或 query。"
        arguments = function["arguments"]
        if isinstance(arguments, str):
            arguments = json.loads(arguments, object_pairs_hook=unique_fields)
        if not isinstance(arguments, dict) or set(arguments).intersection({"action", "tool", "query"}):
            raise ValueError
        args = arguments.copy()
        output = {k: args.pop(k) for k in ("plan", "deliverables") if k in args}
        if name in CONTROL:
            move = {"action": name, **args}
        else:
            issue = "请在 why 写明本次工具调用的目的。"
            move = {"action": "call", "why": args.pop("why"), "query": {"tool": name, **args}}
        native["functionCall"] = {"id": call_id, "name": name}
        return json.dumps({**output, "move": move}, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, KeyError, AttributeError, Failure, RecursionError):
        # The ordinary action validator can offer a bounded repair. No untrusted
        # free text or unaccepted arguments are returned to the next model.
        native["callIssue"] = issue
        return "{}"


class Provider(Protocol):
    """Bind a model and its destination, making at most one generation request per operation."""

    def binding(self) -> dict: ...
    def ready(self) -> bool: ...
    def request(self, operation: str, turn: TurnRequest) -> Receipt: ...


class ConfiguredProvider:
    def __init__(self):
        self.identity = binding()
        self.client = default_executor()

    def binding(self):
        return self.identity.copy()

    def ready(self):
        caps = self.client.capabilities()
        return bool(caps and caps.eligible)

    def request(self, operation, turn):
        if turn.calling == "structured":
            receipt = self.client.discuss(operation, turn.messages, turn.schema, temperature=0)
        elif turn.calling == "functions":
            messages, tools = turn.function_request()
            names = {t["function"]["name"] for t in tools}
            receipt = self.client.functions(operation, messages, tools,
                                            lambda msg, native: decode_call(msg, operation, names, native))
        else:
            raise ValueError("unknown calling mode")
        if (receipt.outcome == "invalid" and receipt.native.get("done") is True
                and receipt.native.get("done_reason") == "length"):
            receipt.native["truncated"] = True
        return receipt


def active() -> Provider:
    return ConfiguredProvider()
