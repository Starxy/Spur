"""Opt-in MCP and fixed CLI tools from reviewed local images. No shell or host programs."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from spur.research import containers

VERSION = "2025-06-18"
SETUP = "本机 MCP 容器不可用，请核对已登记的镜像。"
LIMIT = 65536


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()


@dataclass(frozen=True)
class Extension:
    id: str
    image: str
    name: str
    label: str
    description: str
    schema: dict
    output_schema: dict | None = None
    argv: tuple[str, ...] | None = None

    def validate(self, arguments):
        from jsonschema import Draft202012Validator

        if len(encode(arguments)) > 8192 or not Draft202012Validator(self.schema).is_valid(arguments):
            raise ValueError("扩展参数不符合登记的格式。")

    def run(self, arguments):
        self.validate(arguments)
        output = request(self.image, self, arguments) if self.argv is None else cli_request(self, arguments)
        response = {"stdout": output} if isinstance(output, str) else output
        text = response["stdout"]
        return {"facts": {**response, "stdout": text[:5000], "truncated": len(text) > 5000,
                          "imageName": self.image, "extension": self.name,
                          "transport": "mcp" if self.argv is None else "cli"},
                "rows": [], "omitted": 0}

    def checked_output(self, value):
        from jsonschema import Draft202012Validator

        payload = encode(value)
        if (not isinstance(value, dict) or len(payload) > 16384 or b"\\u0000" in payload
                or self.output_schema and not Draft202012Validator(self.output_schema).is_valid(value)):
            raise ValueError("扩展输出不符合已登记的结构或超过 16 KiB。")
        return value


def check_image(image):
    if not isinstance(image, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("扩展工具需指定本机镜像的完整 ID。")


def _local_schema(schema, *, restrict, depth=0):
    """Bounded structural JSON Schema. Never resolve references, files or network locations."""
    if depth > 4 or not isinstance(schema, dict):
        raise ValueError("工具结构无效或嵌套过深。")
    kind = schema.get("type")
    if depth == 0 and kind != "object":
        raise ValueError("输入和输出必须是对象。")
    allowed = {"type", "title", "description", "default"}
    schema = schema.copy()
    if kind == "object":
        allowed |= {"properties", "required", "additionalProperties"}
        fields = schema.get("properties", {})
        if (not isinstance(fields, dict) or len(fields) > 32 or not isinstance(schema.get("required", []), list)
                or not all(isinstance(k, str) and k in fields for k in schema.get("required", []))
                or type(schema.get("additionalProperties", False)) is not bool
                or not all(isinstance(k, str) and 0 < len(k) <= 64 and "\0" not in k for k in fields)):
            raise ValueError("工具字段或必填项无效。")
        if restrict:
            schema["additionalProperties"] = False
        schema["properties"] = {key: _local_schema(v, restrict=restrict, depth=depth+1)
                                for key, v in fields.items()}
    elif kind == "array":
        allowed |= {"items", "minItems", "maxItems"}
        schema["items"] = _local_schema(schema.get("items"), restrict=restrict, depth=depth+1)
    elif kind in ("string", "integer", "number", "boolean"):
        allowed |= {"minimum", "maximum", "minLength", "maxLength", "enum"}
    else:
        raise ValueError("不支持此工具字段类型。")
    if set(schema) - allowed:
        raise ValueError("只支持本地独立的工具结构定义。")
    return schema


def register(image, item, *, argv=None):
    """Accept self-contained parameter and result descriptions."""
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError

    check_image(image)
    if not isinstance(item, dict) or len(encode(item)) > 8192:
        raise ValueError("工具定义过长或无效。")
    name = item.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][\w.-]{0,47}", name, re.ASCII):
        raise ValueError("无效的工具名。")
    schema = _local_schema(item.get("inputSchema"), restrict=True)
    output = _local_schema(item["outputSchema"], restrict=False) if "outputSchema" in item else None
    try:
        Draft202012Validator.check_schema(schema)
        if output:
            Draft202012Validator.check_schema(output)
    except SchemaError:
        raise ValueError("工具参数定义无效。") from None
    if argv is not None:
        if (not output or not isinstance(argv, list) or len(argv) > 16
                or any(not isinstance(a, str) or "\0" in a or len(a) > 256 for a in argv)):
            raise ValueError("命令行工具需要固定的启动参数和输出结构。")
    digest = sha256(encode([image, item] if argv is None else [image, item, argv])).hexdigest()
    label, description = item.get("title") or name, item.get("description") or name
    if not isinstance(label, str) or not isinstance(description, str) or "\0" in label + description:
        raise ValueError("缺少可读的工具说明。")
    prefix = "mcp_" if argv is None else "cli_"
    return Extension(prefix + name[:26] + "_" + digest[:24], image, name, label[:40], description[:300],
                     schema, output, tuple(argv) if argv is not None else None)


def load_cli(filename):
    if not filename:
        return {}
    payload = Path(filename).read_bytes()
    if len(payload) > 256 * 1024:
        raise ValueError("命令行工具清单超过 256 KiB。")
    entries = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(entries, list) or len(entries) > 16:
        raise ValueError("请提供不超过 16 项的命令行工具清单。")
    result = {}
    for row in entries:
        if not isinstance(row, dict) or set(row) != {"image", "argv", "tool"} or not isinstance(row["argv"], list):
            raise ValueError("每条记录需要 image、argv 和 tool。")
        tool = register(row["image"], row["tool"], argv=row["argv"])
        if tool.id in result:
            raise ValueError("命令行工具重复。")
        result[tool.id] = tool
    return result


def cli_request(tool, arguments):
    """Protocol for a pinned executable. User arguments are data on stdin, never part of argv."""
    def exchange(writer, reader):
        writer.write(encode(arguments) + b"\n")
        writer.close()
        reply = reader.read(16385)
        if len(reply) > 16384:
            raise ValueError("命令行工具返回超过 16 KiB。")
        try:
            return {"stdout": "", "structured": tool.checked_output(json.loads(reply))}
        except (json.JSONDecodeError, UnicodeError, TypeError, RecursionError, OverflowError):
            raise ValueError("命令行工具必须输出一份 JSON 对象。") from None

    return containers.run(tool.image, list(tool.argv), exchange, "请检查已登记的本机命令行工具镜像。")


def load(filename):
    if not filename:
        return {}
    payload = Path(filename).read_bytes()
    if len(payload) > 256 * 1024:
        raise ValueError("工具清单超过 256 KiB。")
    entries = json.loads(payload)
    registered = {}
    for provider in entries:
        for item in provider["tools"]:
            tool = register(provider["image"], item)
            if tool.id in registered or len(registered) == 24:
                raise ValueError("工具清单有重复项或超过 24 个扩展。")
            registered[tool.id] = tool
    return registered


def session(exchange, tool=None, arguments=None):
    """Initialize, discover and optionally call one pinned tool, then close stdin."""
    serial = 0

    def rpc(method, params):
        nonlocal serial
        serial += 1
        response = exchange({"jsonrpc": "2.0", "id": serial, "method": method, "params": params})
        if (not isinstance(response, dict) or response.get("jsonrpc") != "2.0" or response.get("id") != serial
                or "error" in response or not isinstance(response.get("result"), dict)):
            raise ValueError("MCP 未返回匹配的响应。")
        return response["result"]

    info = rpc("initialize", {"protocolVersion": VERSION, "capabilities": {},
                              "clientInfo": {"name": "Spur", "version": "1"}})
    capabilities = info.get("capabilities")
    if info.get("protocolVersion") != VERSION or not isinstance(capabilities, dict) or "tools" not in capabilities:
        raise ValueError("MCP 版本或工具能力不匹配。")
    exchange({"jsonrpc": "2.0", "method": "notifications/initialized"})
    listed, params = [], {}
    for _ in range(6):
        page = rpc("tools/list", params)
        if not isinstance(page.get("tools"), list) or not all(isinstance(t, dict) for t in page["tools"]):
            raise ValueError("MCP 没有返回工具清单。")
        listed.extend(page["tools"])
        if not page.get("nextCursor"):
            break
        params = {"cursor": page["nextCursor"]}
    else:
        raise ValueError("MCP 工具清单分页过多。")
    if tool is None:
        return listed
    matches = [t for t in listed if t.get("name") == tool.name]
    if len(matches) != 1 or register(tool.image, matches[0]).id != tool.id:
        raise ValueError("工具定义已变化，请重新登记并核对权限。")
    tool.validate(arguments)
    result = rpc("tools/call", {"name": tool.name, "arguments": arguments})
    content = result.get("content")
    if (not isinstance(content, list) or not content and "structuredContent" not in result or any(
        not isinstance(c, dict) or c.get("type") != "text" or not isinstance(c.get("text"), str) for c in content
    )):
        raise ValueError("扩展只接受文本结果。")
    text = "\n".join(c["text"] for c in content).replace("\0", "")
    text.encode()
    if result.get("isError"):
        raise ValueError("MCP 工具未完成。" + text[:180])
    if tool.output_schema or "structuredContent" in result:
        return {"stdout": text, "structured": tool.checked_output(result.get("structuredContent"))}
    return text


def request(image, tool=None, arguments=None):
    check_image(image)

    def communicate(writer, reader):
        def exchange(message):
            writer.write(encode(message) + b"\n")
            writer.flush()
            if "id" not in message:
                return None
            for _ in range(8):
                line = reader.readline(LIMIT + 1)
                if not line or len(line) > LIMIT or not line.endswith(b"\n"):
                    raise ValueError("MCP 未返回完整消息或消息超过 64 KiB。")
                response = json.loads(line)
                if not isinstance(response, dict) or "id" in response or "method" not in response:
                    return response
            raise ValueError("MCP 通知过多。")

        return session(exchange, tool, arguments)

    try:
        return containers.run(image, [], communicate, SETUP)
    except (json.JSONDecodeError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ValueError("MCP 响应不是支持的消息格式。") from None
