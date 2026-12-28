"""A deliberately tiny loopback service. It never touches files or starts a process."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from spur.db import new_id


@contextmanager
def local_mcp():
    marker = new_id()[:8]
    state = {"calls": [], "marker": marker, "version": "1", "stream": False}

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_DELETE(self):
            self.send_response(204)
            self.end_headers()

        def do_POST(self):
            if self.path != "/mcp" or "authorization" in self.headers:
                self.send_error(400)
                return
            payload = json.loads(self.rfile.read(int(self.headers["content-length"])))
            name = payload["method"]
            if name != "initialize" and self.headers.get("Mcp-Session-Id") != marker:
                self.send_error(400)
                return
            if name == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
                return
            if name == "initialize":
                result = {
                    "protocolVersion": "2025-06-18",
                    "serverInfo": {"name": "synthetic", "version": state["version"]},
                    "capabilities": {"tools": {}},
                }
            elif name == "tools/list":
                spec = {
                    "name": "trial_rule",
                    "description": "查询本组合成数据的判定规则和唯一编号。无参数。",
                    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                    "annotations": {
                        "readOnlyHint": True,
                        "destructiveHint": False,
                        "openWorldHint": False,
                    },
                }
                result = {
                    "tools": [
                        spec,
                        {**spec, "name": "write_rule", "annotations": {"readOnlyHint": False}},
                    ]
                }
            elif name == "tools/call":
                state["calls"].append(payload["params"])
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": state.get(
                                "text", f"规则编号 MX-{marker}。以均方误差较小者为优，两者相等则并列。"
                            ),
                        }
                    ]
                }
            else:
                self.send_error(400)
                return
            raw = json.dumps(
                {"jsonrpc": "2.0", "id": payload["id"], "result": result}, ensure_ascii=False
            ).encode()
            self.send_response(200)
            if state["stream"]:
                self.send_header("content-type", "text/event-stream")
                raw = b"event: message\ndata: " + raw + b"\n\n"
            else:
                self.send_header("content-type", "application/json")
            if name == "initialize":
                self.send_header("Mcp-Session-Id", marker)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, state
        finally:
            server.shutdown()
            thread.join(timeout=2)
