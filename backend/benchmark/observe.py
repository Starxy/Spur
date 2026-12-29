"""Local benchmark telemetry only. Do not retain raw RPC payloads, tickets or account data."""

import time
from contextvars import ContextVar

from spur.wire import Connection

current = ContextVar("current", default=None)


class ObservedConnection(Connection):
    def call(self, method, params):
        trace = current.get()
        if trace is not None and method in ("turn/start", "session/prompt"):
            blocks = params.get("input", params.get("prompt", []))
            trace["prompt_chars"] = sum(len(part.get("text", "")) for part in blocks)
        result = super().call(method, params)
        if trace is not None and method == "session/prompt":
            trace["stop"] = result.get("stopReason")
            usage = result.get("usage")
            if isinstance(usage, dict):
                trace["usage"] = {k: v for k, v in usage.items() if isinstance(v, int)}
        return result

    def wait_for(self, match):
        trace = current.get()
        if trace is None:
            return super().wait_for(match)

        def observe(msg):
            params = msg.get("params") or {}
            method = msg.get("method")
            if method == "thread/tokenUsage/updated":
                total = (params.get("tokenUsage") or {}).get("total") or {}
                trace["usage"] = {k: v for k, v in total.items() if type(v) is int}
            if method == "item/completed":
                item = params["item"]
                if item["type"] in ("mcpToolCall", "commandExecution", "fileChange"):
                    trace["calls"].append([item.get("tool") or item["type"], item.get("status")])
            if method == "session/update":
                update = params["update"]
                if update["sessionUpdate"] == "usage_update":
                    trace["context_used"] = update.get("used")
            if method == "error":
                trace["errors"].append("retry" if params.get("willRetry") else "error")
            return match(msg)

        return super().wait_for(observe)


def trace_turn(job, files_only):
    entry = {
        "id": job.id,
        "member": job.member["name"],
        "runtime": job.member["runtime"],
        "terminal": job.member["terminal"],
        "environment": job.member["environment"],
        "tools": [] if files_only else job.tools,
        "resuming": bool(job.native),
        "calls": [],
        "errors": [],
        "usage": None,
        "started": time.monotonic(),
    }
    current.set(entry)
    return entry
