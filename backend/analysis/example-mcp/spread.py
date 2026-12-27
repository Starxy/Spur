"""Small standalone MCP stdio example for the optional offline extension check."""

import json
import math
import statistics
import sys

TOOL = {
    "name": "spread", "title": "样本离散程度", "description": "对一列逗号分隔的数值计算中位数和绝对中位差。",
    "inputSchema": {"type": "object", "properties": {"values": {"type": "string", "maxLength": 500}},
                    "required": ["values"], "additionalProperties": False},
}


def answer(method, params):
    if method == "initialize":
        return {"protocolVersion": "2025-06-18", "serverInfo": {"name": "spread", "version": "1"},
                "capabilities": {"tools": {}}}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call" and params["name"] == TOOL["name"]:
        try:
            values = [float(x) for x in params["arguments"]["values"].split(",")]
            if not all(math.isfinite(v) for v in values):
                raise ValueError
            middle = statistics.median(values)
            spread = statistics.median(abs(v - middle) for v in values)
            return {"content": [{"type": "text", "text": f"中位数 {middle:g}，绝对中位差 {spread:g}"}]}
        except (ValueError, KeyError):
            return {"isError": True, "content": [{"type": "text", "text": "请提供用逗号分隔的数值。"}]}
    if method == "ping":
        return {}
    raise ValueError


for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    response = {"jsonrpc": "2.0", "id": request["id"]}
    try:
        response["result"] = answer(request["method"], request.get("params", {}))
    except (ValueError, KeyError):
        response["error"] = {"code": -32601, "message": "Method not found"}
    print(json.dumps(response, ensure_ascii=False), flush=True)
