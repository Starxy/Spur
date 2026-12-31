"""Bounded Streamable HTTP transport for MCP server discovery."""

import http.client
import json
import re
import time
from urllib.parse import urlsplit

from .db import Problem, encode

VERSION = "2025-06-18"
MAX_RESPONSE = 256 * 1024
UNAVAILABLE = "无法核对 MCP 服务。请检查地址、协议、工具说明和服务状态。"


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
    def __init__(self, *, url):
        self.url = urlsplit(url)
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self.deadline = time.monotonic() + 12
        self.seq = 0

    def channel(self, timeout):
        cls = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        return cls(self.url.hostname, self.url.port, timeout=timeout)

    def request(self, method, params=None, *, notify=False):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Problem("MCP 服务超时。")
        self.seq += 1
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            message["id"] = self.seq
        channel = self.channel(min(8, remaining))
        try:
            channel.request(
                "POST", self.url.path or "/", body=encode(message).encode(), headers=self.headers
            )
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
            channel = self.channel(2)
            try:
                channel.request("DELETE", self.url.path or "/", headers=self.headers)
                channel.getresponse().close()
            finally:
                channel.close()
