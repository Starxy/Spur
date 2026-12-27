"""Run the built React workbench against a disposable database and the real worker."""

import json
import os
import subprocess
import sys

from .database import ROOT
from .service import workbench
from .test_executor import receiver

if __name__ == "__main__":
    # Keep the child process on the same test-only loopback receiver as the web app.
    from spur.diagnosis import executor
    from spur.worker import main

    executor.PORT = int(sys.argv.pop(1))
    main()


def test_workbench_in_chromium(db, monkeypatch, receiver, tmp_path):
    # A real HTTP exchange, with an isolated stand-in instead of the user's model.
    envelope = receiver.body

    def reply(body):
        context = json.loads(body["messages"][1]["content"])
        if context.get("protocol") == "inquiry/v1":
            from .test_inquiries import passage
            return envelope | {"message": {"role": "assistant", "content": json.dumps(passage(context))}}
        if context.get("protocol") == "short_answers/v1":
            if context["allowed"] == ["report"]:
                reply = ("report", "overlap", "两组原答的选项格式是否相同？")
            elif context["history"]:
                assert context["eligibleIds"] == ["Q17"]
                reply = ("finish", "overlap", "在两份原答里都能直接找到选项吗？")
            else:
                reply = ("overlap", "counts")
            answer = dict(zip(("action", "evidence", "text"), reply))
            if reply[0] in ("finish", "report"):
                answer["focusId"] = "Q17"
            return envelope | {"message": {"role": "assistant", "content": json.dumps(answer)}}
        if "角色" in context:
            answer = context["角色"]["name"] + "的意见：先核对样本。"
            if "可指派的成员" in context:
                answer = json.dumps({"answer": "核对后再分析。", "tasks": [
                    {"owner": "stats", "title": "复查统计假设", "detail": "逐一列出比较条件"},
                    {"owner": "data", "title": "核对材料清单", "detail": "返回版本列表"},
                ]})
            return envelope | {"message": {"role": "assistant", "content": answer}}
        log = context["log"]
        if log["lines"][0]["line"] == 2:
            return None  # Disconnect after receiving the request.
        answer = {
            "findings": [{"id": "Q48", "status": "skip_recorded",
                          "citation": {"rev": log["rev"], "line": 3, "quote": "Q48 skipped: 未找到原答文件"}}],
            "explanation": "本次导出跳过了 Q48，尚未核实其他版本是否有原答。",
            "nextStep": "inspect_latest_export",
        }
        return envelope | {"message": {"role": "assistant", "content": json.dumps(answer)}}

    receiver.body = reply
    frontend = ROOT.parent / "frontend"
    monkeypatch.setenv("SPUR_ENV", "development")
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPUR_") and k != "NO_COLOR"}
    # Do not replace the assets of a running workbench while running the suite.
    dist = tmp_path / "browser"
    subprocess.run(
        ["node", "node_modules/vite/bin/vite.js", "build", "--outDir", str(dist)],
        cwd=frontend, env=env, check=True, timeout=60,
    )
    worker = subprocess.Popen(
        [sys.executable, "-m", "tests.browser", str(receiver.server_port), "--accept-reports", "--team-reviews"], cwd=ROOT,
        env={**env, "SPUR_ENV": "development", "SPUR_DATABASE_URL": db.url.render_as_string(hide_password=False)},
        stdin=subprocess.DEVNULL,
    )
    try:
        with workbench(db, dist) as origin:
            subprocess.run(
                ["node", "node_modules/@playwright/test/cli.js", "test"],
                cwd=frontend, env={**env, "SPUR_BROWSER_TEST_URL": origin},
                check=True, timeout=150,
            )
            assert worker.poll() is None
            assert all(url == "/api/chat" for url, _ in receiver.attempts)
            packets = [json.loads(body["messages"][1]["content"]) for _, body in receiver.attempts]
            assert len([p for p in packets if p.get("protocol") == "short_answers/v1"]) == 3
            assert len([p for p in packets if p.get("protocol") == "inquiry/v1"]) == 11
            assert sorted(p["角色"]["name"] for p in packets if "角色" in p) == sorted([
                "小数", "方差", "知远", "知远", "图灵",
            ])
            quotes, = [p["引用的答复"] for p in packets if "引用的答复" in p]
            assert {a["name"] for a in quotes} == {"小数", "方差"}
            excerpts = [p["log"]["lines"] for p in packets if "log" in p]
            assert len(excerpts) == 3
            assert [{"line": 2, "quote": "Q47 written"}] in excerpts
            assert excerpts.count([{"line": 3, "quote": "Q48 skipped: 未找到原答文件"}]) == 2
    finally:
        worker.terminate()
        worker.wait(timeout=10)
