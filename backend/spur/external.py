"""Small loopback MCP client. Only an explicitly selected, pinned tool can be called.

Spur does not launch a user-supplied process or import app configuration. A server's
read-only annotation is its claim, not an OS sandbox. Only use trusted local services.
"""

import http.client
import json
import math
import re
import time
from contextlib import contextmanager, suppress

from .db import Problem, encode, event, new_id, now, one, transaction
from .materials import digest
from .resources import MCP_INFO
from .work_tools import authorize

VERSION = "2025-06-18"
MAX_RESPONSE = 256 * 1024
TYPES = {"string": str, "number": (int, float), "integer": int, "boolean": bool}
UNAVAILABLE = "无法核对本机 MCP 服务。请检查端口、协议、工具说明和服务状态。"


def unpack(response):
    mime = response.headers.get_content_type()
    if mime == "application/json":
        raw = response.read(MAX_RESPONSE + 1)
    elif mime == "text/event-stream":
        raw = b""
        total = 0
        while total <= MAX_RESPONSE:
            line = response.readline(MAX_RESPONSE + 1)
            total += len(line)
            if not line or not line.strip() and raw:
                break
            if line.startswith(b"data:"):
                raw += line[5:].lstrip()
        if total > MAX_RESPONSE:
            raise Problem("MCP 响应超出上限。")
    else:
        raise Problem(UNAVAILABLE)
    if len(raw) > MAX_RESPONSE:
        raise Problem("MCP 响应超出上限。")
    return json.loads(raw)


class Session:
    def __init__(self, port):
        self.port = port
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self.deadline = time.monotonic() + 12
        self.seq = 0

    def request(self, method, params=None, *, notify=False):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Problem("MCP 服务超时。")
        self.seq += 1
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            message["id"] = self.seq
        channel = http.client.HTTPConnection("127.0.0.1", self.port, timeout=min(5, remaining))
        try:
            channel.request("POST", "/mcp", body=encode(message).encode(), headers=self.headers)
            response = channel.getresponse()
            if notify and response.status == 202:
                return
            if response.status != 200:
                raise Problem(UNAVAILABLE)
            if method == "initialize" and (sid := response.getheader("Mcp-Session-Id")):
                if not re.fullmatch(r"[!-~]{1,256}", sid):
                    raise Problem(UNAVAILABLE)
                self.headers["Mcp-Session-Id"] = sid
            payload = unpack(response)
            if (
                payload.get("jsonrpc") != "2.0"
                or payload.get("id") != self.seq
                or "error" in payload
                or not isinstance(payload.get("result"), dict)
            ):
                raise Problem(UNAVAILABLE)
            return payload["result"]
        finally:
            channel.close()

    def close(self):
        if "Mcp-Session-Id" in self.headers:
            channel = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
            try:
                channel.request("DELETE", "/mcp", headers=self.headers)
                channel.getresponse().close()
            finally:
                channel.close()


def usable(tool):
    hints = tool.get("annotations") or {}
    schema = tool.get("inputSchema") or {}
    fields = schema.get("properties", {})
    required = schema.get("required", [])
    return (
        isinstance(hints, dict)
        and hints.get("readOnlyHint") is True
        and not hints.get("destructiveHint")
        and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", tool.get("name", ""))
        and isinstance(tool.get("description", ""), str)
        and len(tool.get("description", "")) <= 1200
        and schema.get("type") == "object"
        and isinstance(fields, dict)
        and len(fields) <= 16
        and isinstance(required, list)
        and set(required) <= fields.keys()
        and set(schema)
        <= {"type", "properties", "required", "additionalProperties", "title", "description"}
        and all(
            re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key)
            and isinstance(p, dict)
            and p.get("type") in TYPES
            and set(p)
            <= {
                "type",
                "title",
                "description",
                "default",
                "enum",
                "maximum",
                "minimum",
                "maxLength",
                "minLength",
            }
            for key, p in fields.items()
        )
        and len(encode(schema)) <= 8192
    )


@contextmanager
def connect(port):
    client = Session(port)
    try:
        info = client.request(
            "initialize",
            {
                "protocolVersion": VERSION,
                "capabilities": {},
                "clientInfo": {"name": "spur", "version": "0.1.0"},
            },
        )
        if info.get("protocolVersion") != VERSION or "tools" not in info["capabilities"]:
            raise Problem(UNAVAILABLE)
        client.headers["MCP-Protocol-Version"] = VERSION
        client.request("notifications/initialized", notify=True)
        result = client.request("tools/list")
        if result.get("nextCursor") or len(result["tools"]) > 128:
            raise Problem("请接入工具较少、无需分页的本机服务。")
        items = {}
        for tool in result["tools"]:
            if not usable(tool):
                continue
            name = tool["name"]
            if name in items:
                raise Problem("服务返回了同名工具。")
            signature = json.dumps([info["serverInfo"], tool], sort_keys=True, allow_nan=False)
            items[name] = {
                "name": name,
                "description": tool.get("description", ""),
                "schema": tool["inputSchema"],
                "sha256": digest(signature.encode()),
            }
        yield client, items
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
    ) as exc:
        raise Problem(UNAVAILABLE) from exc
    finally:
        with suppress(OSError, http.client.HTTPException):
            client.close()


def inspect(port):
    with connect(port) as (_, items):
        return list(items.values())


def register(path, form):
    with connect(form.port) as (_, items):
        item = items.get(form.name)
        if not item or item["sha256"] != form.sha256:
            raise Problem("工具定义已更改。请重新检查后选择。")
    with transaction(path) as db:
        db.execute(
            """INSERT INTO mcp_tools VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(port,name,sha256) DO NOTHING""",
            (
                "ext_" + new_id()[:16],
                form.label,
                form.port,
                form.name,
                item["description"],
                encode(item["schema"]),
                form.sha256,
                now(),
            ),
        )
        return one(
            db,
            f"SELECT {MCP_INFO} FROM mcp_tools WHERE port=? AND name=? AND sha256=?",
            (form.port, form.name, form.sha256),
        )


def describe(db, tool):
    item = one(db, "SELECT * FROM mcp_tools WHERE id=?", (tool,))
    return {
        "name": item["id"],
        "description": f"本机 MCP · {item['label']} / {item['name']}。{item['description']}",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True},
        "inputSchema": {**json.loads(item["schema_json"]), "additionalProperties": False},
    }


def validate(schema, args):
    fields = schema.get("properties", {})
    invalid = Problem("本机工具参数与登记的定义不符。")
    if (
        len(encode(args).encode()) > 8192
        or set(args) - fields.keys()
        or set(schema.get("required", [])) - args.keys()
    ):
        raise invalid
    for key, value in args.items():
        field = fields[key]
        kind = field["type"]
        if (
            not isinstance(value, TYPES[kind])
            or (type(value) is bool and kind != "boolean")
            or "enum" in field
            and value not in field["enum"]
            or kind == "string"
            and not field.get("minLength", 0) <= len(value) <= field.get("maxLength", 8192)
            or kind in ("integer", "number")
            and not (
                math.isfinite(value)
                and field.get("minimum", -math.inf) <= value <= field.get("maximum", math.inf)
            )
        ):
            raise invalid


def call(path, ticket, tool, args):
    with transaction(path, write=False) as db:
        authorize(db, ticket, tool)
        record = one(db, "SELECT * FROM mcp_tools WHERE id=?", (tool,))
    with connect(record["port"]) as (client, items):
        item = items.get(record["name"])
        if not item or item["sha256"] != record["sha256"]:
            raise Problem("MCP 服务或工具定义与登记版本不符，未发送参数。")
        validate(item["schema"], args)
        with transaction(path) as db:
            identity, _ = authorize(db, ticket, tool)
            event(
                db,
                identity["id"],
                "tool",
                "调用本机 MCP · " + record["label"],
                f"127.0.0.1:{record['port']}/mcp · {record['name']} · {record['sha256'][:10]}\n参数字段 "
                + ", ".join(args),
            )
        result = client.request("tools/call", {"name": record["name"], "arguments": args})
        if result.get("isError"):
            raise Problem("本机 MCP 工具返回执行失败。")
        text = "\n".join(block["text"] for block in result["content"] if block["type"] == "text")
        if not text or len(text) > 16000:
            raise Problem("本机工具只能返回不超过 16000 个字符的文字。")
    with transaction(path) as db:
        identity, _ = authorize(db, ticket, tool)
        save = tool in json.loads(identity["member_json"]).get("save_responses", [])
        data = text.encode()
        checksum = digest(data)
        event_id = event(
            db,
            identity["id"],
            "tool",
            "本机 MCP 已返回 · " + record["label"],
            f"{len(text)} 个字符 · " + ("已保存返回正文" if save else "仅保留摘要"),
        )
        db.execute(
            "INSERT INTO mcp_receipts VALUES (?,?,?,?,?,?)",
            (event_id, tool, record["sha256"], checksum, len(data), text if save else None),
        )
    return {"text": text, "sha256": checksum}


def receipt(path, event_id):
    with transaction(path, write=False) as db:
        item = one(
            db,
            """SELECT r.body AS text,r.sha256,r.size,r.tool_sha256,m.sha256 AS definition
                           FROM mcp_receipts r JOIN mcp_tools m ON m.id=r.tool_id WHERE r.event_id=?""",
            (event_id,),
        )
    if item["text"] is None:
        raise Problem("本次调用仅保留摘要，未授权保存正文。", 404)
    data = item["text"].encode()
    if (
        len(data) != item["size"]
        or digest(data) != item["sha256"]
        or item["definition"] != item["tool_sha256"]
    ):
        raise Problem("本机工具返回记录校验失败，无法展示原文。")
    return {"text": item["text"], "sha256": item["sha256"]}
