"""Exercise the actual HTTP/SQLite/worker path with synthetic instead of paid model turns."""

import os
import tempfile
import time
from pathlib import Path

import uvicorn

from spur.api import create_app
from spur.config import Paths
from spur.db import Problem, new_id, now
from spur.materials import read_material
from spur.worker import Connections, Worker
from spur.workspace import prepare_files


class SimulatedConnections(Connections):
    def refresh(self, name):
        self.checks[name] = {
            "version": "UI test",
            "models": [
                {"id": key, "name": key, "default": i == 0}
                for i, key in enumerate(
                    ["gpt-6.3-astra", "gpt-6.2-sol"]
                    if name == "codex"
                    else ["gemini-4-neon", "gemini-4-carbon"]
                )
            ],
            "terminal": ["read", "write"] if name == "codex" else [],
            "checking": False,
            "error": "",
            "checked_at": now(),
        }
        self.ready[name].set()

    def execute(self, job):
        self.validate(job)
        if job.body == "模拟连接中断" and not hasattr(self, "failed"):
            self.failed = True
            raise Problem("运行时连接已断开，请重新检查连接。")
        folder, files = prepare_files(
            job.paths, job.session, job.materials, job.member["terminal"] != "off"
        )
        job.connected(
            job.native or new_id(),
            job.member["runtime"],
            job.member["model"],
            "thread/resume" if job.native else "thread/start",
        )
        job.sending()
        job.accepted(new_id())
        if job.body == "模拟回执丢失":
            raise TimeoutError
        job.note("progress", "成员进展", "逐项核对授权材料。")
        for _ in range(120 if "慢速" in job.body else 5):
            if job.stopping():
                return {"status": "cancelled"}
            time.sleep(0.08)
        if files:
            for record in files:
                read_material(job.path, job.ticket, {"id": record["id"]})
            first = files[0]["name"]
            answer = (
                f"**暂缓扩大规模。** 在《{first}》中，48 道题有 47 条导出记录，缺少 Q48。\n\n"
                "建议先核对两处信息。\n\n1. 检查清单第 49 行是否包含 Q48。\n"
                "2. 对照导出日志，确认缺失发生在生成还是导出时。\n\n缺少记录不能直接算作答错。"
            )
        else:
            answer = "还需要题号清单和导出记录，才能判断能否扩大规模。"
        if job.member["terminal"] == "write":
            (folder / "outputs" / "复核记录.md").write_bytes(answer.encode("utf-8"))
        if job.quote:
            answer = "已核对引用的答复。\n\n" + answer
        return {"status": "done", "answer": answer}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="spur-v2-ui-") as base:
        paths = Paths(Path(base), Path(base) / "disabled")
        port = int(os.environ.get("SPUR_TEST_PORT", "18965"))
        ui = Path(__file__).resolve().parents[2] / "frontend" / "build" / "test"
        app = create_app(paths, port, ui, Worker(paths, SimulatedConnections(paths)))
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
