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
    os.environ["SPUR_MODEL_PROVIDER"] = "ollama"
    from spur.diagnosis import executor
    from spur.worker import main

    executor.PORT = int(sys.argv.pop(1))
    main()


def library_team(context):
    # Only the test model supplies these moves. The real worker executes the tools.
    if context.get("phase") == "review":
        proposal = context["proposal"]
        need = proposal["action"] == "needs_input"
        passage = proposal["passages"][0]
        return {"move": {"action": "assess", "checks": [
            {"id": goal["id"], "outcome": "needs_input" if need else passage["id"],
             "reason": "缺少相同条件的复测记录。" if need else "计时表支持这项判断。",
             "cites": passage["cites"]} for goal in context["requirements"]
        ]}}
    history = context["history"]
    if context.get("question") in ("有几批书？", "各批的最新用时是多少？"):
        if not history:
            return {"plan": ["查看批次"], "move": {"action": "call", "why": "核对批次。",
                                                  "query": {"tool": "inspect", "sources": ["M1"]}}}
        results = [{"result": "计时表共有 2 批。", "cites": ["E1"]}]
        if context["question"] == "各批的最新用时是多少？":
            results.append({"result": "用时为 903 分钟。", "cites": ["E1"]})
        return {"move": {"action": "answer", "findings": results, "next": ""}}
    if not history:
        return {"plan": ["比较各批耗时", "核实异常批次"], "move": {
            "action": "delegate", "member": "小数", "task": "每批耗时都减少了吗？", "why": "需要核对同批记录。",
        }}
    seen = [t["observation"] for t in history if "observation" in t]
    if not seen:
        return {"move": {"action": "call", "why": "计算各批用时差。", "query": {
            "tool": "sql", "sources": ["M1"], "sql": "SELECT 批次, 原来, 现在, 现在 - 原来 AS 差值 FROM M1",
        }}}
    slower = any(row[-1] > 0 for row in seen[0]["result"]["rows"])
    cites = [item["id"] for item in seen]
    if context["actor"] == "lead":
        if not slower:
            return {"move": {"action": "answer", "findings": [
                {"result": "每批都变快了。", "cites": cites},
                {"result": "R2 用时由 22 变为 20。", "cites": cites},
            ], "next": "在相同条件下再测一次。"}}
        return {"move": {"action": "needs_input", "cites": cites, "summary": "检修期间的数据还要复查。",
                         "next": "在相同条件下再测一次。"}}
    if slower and len(seen) == 1:
        return {"move": {"action": "call", "why": "这批书上架时发生了什么？",
                         "query": {"tool": "search", "sources": ["M2"], "term": "R2"}}}
    return {"move": {"action": "report", "finding": "R2 遇到检修。" if slower else "两批用时都减少。",
                     "limit": "只核实了所选批次。", "cites": cites}}


def test_workbench_in_chromium(db, monkeypatch, receiver, tmp_path):
    # A real HTTP exchange, with an isolated stand-in instead of the user's model.
    envelope = receiver.body

    def reply(body):
        context = json.loads(body["messages"][1]["content"])
        if context.get("protocol") == "inquiry/v2":
            return envelope | {"message": {"role": "assistant", "content": json.dumps(library_team(context))}}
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
            inquiries = [p for p in packets if p.get("protocol") == "inquiry/v2"]
            assert sum(p.get("question") == "有几批书？" for p in inquiries) == 3
            failed = [p for p in inquiries if p.get("question") == "各批的最新用时是多少？"]
            assert len(failed) == 4
            assert failed[2]["gap"]["unverified"] == ["903"]
            assert failed[3]["gap"]["reconsider"] and "903" not in str(failed[3]["gap"])
            assert all("用时为 903 分钟" not in str(p) for p in failed)
            assert len([p for p in inquiries if p.get("phase") == "review"]) == 7
            assert len(inquiries) == 13 + 2 + 4 + 7
            assert not any(p.get("protocol") == "inquiry/v1" for p in packets)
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
