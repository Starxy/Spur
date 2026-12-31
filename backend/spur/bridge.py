"""Isolated STDIO MCP server. The runtime supplies a short-lived ticket, never a path argument."""

import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    # Invoked as python -I -u <absolute file>, working directory is untrusted.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spur import __version__, collaboration, desktop_folders, work_tools
from spur.db import Problem, encode, transaction
from spur.materials import CHUNK, MAX_TEXT, read_material, ticket_identity

READER = {
    "name": "read_material",
    "description": f"读取本轮获准材料的文字。用 offset 和 length 定位片段，单次最多 {CHUNK} 字符。按需从 nextOffset 继续。",
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    "inputSchema": {
        "type": "object",
        "required": ["id"],
        "additionalProperties": False,
        "properties": {
            "id": {"type": "string"},
            "offset": {"type": "integer", "minimum": 0, "maximum": MAX_TEXT + 10000},
            "length": {"type": "integer", "minimum": 1, "maximum": MAX_TEXT + 10000},
        },
    },
}


def handle(path: Path, token: str, method: str, params: dict):
    if method == "initialize":
        return {
            "protocolVersion": params["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "spur", "version": __version__},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        with transaction(path, write=False) as db:
            identity = ticket_identity(db, token)
            who = collaboration.actor(db, identity["id"])
            tools = desktop_folders.available(db, work_tools.names(db, identity, who))
            return {
                "tools": [
                    READER
                    if name == READER["name"]
                    else work_tools.describe(db, name, claim_review=bool(who and who.claim_review))
                    for name in tools
                ]
            }
    if method == "tools/call":
        name = params["name"]
        args = params.get("arguments", {})
        if not isinstance(args, dict) or not isinstance(name, str):
            raise ValueError
        if name == READER["name"]:
            result = read_material(path, token, args)
        elif name in collaboration.TOOLS:
            result = collaboration.invoke(path, token, name, args)
        else:
            result = work_tools.invoke(path, token, name, args)
        return {"content": [{"type": "text", "text": encode(result)}], "isError": "error" in result}
    raise NotImplementedError


def main():
    token = os.environ.pop("SPUR_TICKET")
    path = Path(os.environ.pop("SPUR_DB"))
    for line in sys.stdin.buffer:
        message = json.loads(line)
        if "id" not in message:
            continue
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        try:
            reply["result"] = handle(path, token, message["method"], message.get("params") or {})
        except Problem:
            reply["error"] = {"code": -32001, "message": "本轮访问已结束。"}
        except NotImplementedError:
            reply["error"] = {"code": -32601, "message": "Unsupported method"}
        except (KeyError, TypeError, ValueError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
