"""Exercise the actual HTTP/SQLite/worker path with synthetic instead of paid model turns."""

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn

from spur import resources, room_files
from spur.api import create_app
from spur.bridge import handle
from spur.config import Paths, model_option
from spur.db import Problem, new_id, now
from spur.materials import read_material
from spur.worker import Connections, Worker
from spur.workspace import prepare_files, workspace

from . import ui_project
from .office_fixture import BOOK, archive


def simulated_app(paths, *args, **kwargs):
    app = create_app(paths, *args, **kwargs)

    projects = {}

    @app.post("/api/test/project")
    def project():
        if "main" not in projects:
            projects["main"] = ui_project.create(paths)
        return projects["main"]

    @app.post("/api/test/reading")
    def reading():
        if "reading" not in projects:
            projects["reading"] = ui_project.create(paths, reading=True)
        return projects["reading"]

    return app


class SimulatedConnections(Connections):
    def refresh(self, name):
        self.checks[name] = {
            "state": "ready",
            "version": "UI test",
            "python": name == "codex",
            "models": [
                {**model_option(name, key, key), "efforts": ["low", "medium", "high"]}
                for key in (
                    ["gpt-6.3-astra", "gpt-6.2-sol"]
                    if name == "codex"
                    else ["gemini-4-neon", "gemini-4-hydrogen", "gemini-4-carbon"]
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
            job.paths,
            job.session,
            job.materials,
            not job.shared_cwd and (job.native_tools or job.member["terminal"] != "off"),
        )
        job.connected(
            job.native or new_id(),
            job.member["runtime"],
            job.member["model"],
            ("thread/resume" if job.native else "thread/start")
            if job.member["runtime"] == "codex"
            else ("session/resume" if job.native else "session/new"),
            job.requested_effort or "high",
        )
        job.sending()
        job.accepted(new_id())
        if job.body == "模拟回执丢失":
            raise TimeoutError
        if job.body == "本轮模拟成员失败":
            return {"status": "failed", "error": "合成成员执行失败。"}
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
        simulate_tools = job.body in (
            "模拟查先例和核对样本",
            "把 #「摘要.md」 里的样本人数改为 480 人。",
            "摘要里现在写了多少人？",
        )
        if job.team and (role := job.team["data"].get("panel_role")):
            assert not job.directory and not job.native_tools
            assert set(job.tools) <= {"read_material", "search_material", "read_skill"}
            if role == "chair":
                opinions = job.team["data"]["opinions"]
                assert all(item["body"] for item in opinions)
                answer = f"汇总了 {len(opinions)} 份意见。"
            else:
                assert "opinions" not in job.team["data"]
                answer = job.member["name"] + " 单独作答。"
        elif (job.team and job.team["tools"]) or simulate_tools:
            answer = self.respond(job)
        if (
            job.body == "讨论缺失记录"
            and job.team
            and (discussion := job.team["data"].get("group_discussion"))
        ):
            names = {p["role"]: p["name"] for p in discussion["members"]}
            match job.member["role"]:
                case "统筹" if discussion["opening"]:
                    answer = f"少了一行。@{names['保管']} 能确认编号吗？"
                case "保管":
                    answer = f"缺失的是 Q48。@{names['统筹']} 应该排除吗？"
                case "统筹":
                    answer = "保留 Q48，先核查导出过程。"
                case _:
                    answer = "[[PASS]]"
        if job.member["terminal"] == "write" and job.body == "模拟提交工作簿":
            (folder / "outputs" / "复核台账.xlsx").write_bytes(archive(BOOK))
        elif job.member["terminal"] == "write":
            (folder / "outputs" / "复核记录.md").write_bytes(answer.encode("utf-8"))
        if job.quote:
            answer = "已核对引用的答复。\n\n" + answer
        return {"status": "done", "answer": answer}

    def respond(self, job):
        # Deterministic test-only counterpart. The real Connections calls the selected runtime.
        def use(tool, **args):
            response = handle(job.path, job.ticket, "tools/call", {"name": tool, "arguments": args})
            result = json.loads(response["content"][0]["text"])
            if "error" in result:
                raise AssertionError(result)
            return result

        def deliver(tool, body, **args):
            return use(tool, request_id=new_id(), body=body, **args)

        def write_output(name, text):
            assert job.native_tools and not job.shared_cwd
            (workspace(job.paths, job.session) / "outputs" / name).write_text(text, encoding="utf-8")

        if job.team and job.team["data"].get("claim_review"):
            assert len(job.materials) == 1 and not job.native_tools and not job.directory
            deliver(
                "submit_result",
                "设备同时变化，无法识别方法增量。",
                assessment="partial",
                task_id=job.team["data"]["task_id"],
            )
            return "已独立复核。"

        if job.body == "模拟提交科研判断":
            statement = "新方法或可降低误差。"
            deliver(
                "submit_result",
                statement + " 先做跨设备复验。",
                task_id=job.team["data"]["task_id"],
                hypotheses=[
                    {
                        "label": "迁移",
                        "statement": statement,
                        "alternative": "新设备更稳定。",
                        "test": "保持设备不变再比较。",
                    }
                ],
                claims=[
                    {
                        "label": "误差",
                        "hypothesis": "迁移",
                        "statement": statement,
                        "population": "新站点",
                        "comparison": "只改方法",
                        "basis": [
                            {
                                "source": job.materials[0],
                                "quote": "相同样本更换了设备和方法。",
                                "study": "台站研究",
                                "version": "预印本表 1",
                                "doi": "10.1234/sensors",
                                "population": "开发站点",
                                "comparison": "同时改设备和方法",
                                "relation": "partial",
                                "reason": "设备变化可解释结果。",
                            }
                        ],
                    }
                ],
            )
            return "已提交科研判断。"

        if job.body in ("把 #「摘要.md」 里的样本人数改为 480 人。", "摘要里现在写了多少人？"):
            if job.shared_cwd:
                assert not any(t.endswith("room_file") for t in job.tools)
                with room_files.native_directory(job) as folder:
                    abstract = folder / "摘要.md"
                    text = abstract.read_text("utf-8")
                    if job.body == "摘要里现在写了多少人？":
                        return text
                    abstract.write_text(text.replace("待核对", "480 人"), "utf-8")
                    (folder / "记录").mkdir(exist_ok=True)
                    (folder / "记录/修改.md").write_text("已核对人数。", "utf-8")
                return "摘要.md 中的样本人数已改为 480 人。"
            if "#「" in job.body:
                path = job.body.split("#「")[1].split("」")[0]
            else:
                found = use("search_room_files", query="样本")
                (hit,) = found["matches"]
                path = hit["path"]
            item = use("read_room_file", path=path)
            if job.body == "摘要里现在写了多少人？":
                assert "edit_room_file" not in job.tools
                return item["text"]
            use(
                "edit_room_file",
                path=item["path"],
                version=item["version"],
                old_text="待核对",
                new_text="480 人",
            )
            use("write_room_file", path="记录/修改.md", text="已核对人数。")
            return "摘要.md 中的样本人数已改为 480 人。"

        if job.body == "模拟跨资料集回读":
            run = use("search_library", terms=["PANEL"])
            (hit,) = run["results"]
            reading = use("read_material", id=hit["id"], offset=hit["start"], length=len(hit["excerpt"]))
            assert reading["text"] == hit["excerpt"]
            deliver("record_finding", "已定位阅读笔记。", kind="finding", receipt=run["receipt"], hit=1)
            deliver(
                "submit_report",
                "查到授权版本中的对照说明。检索记录 `" + run["receipt"] + "`",
                takeaway="查到对照说明。比较结果前仍要确认原文版本。",
                source_ids=[run["receipt"]],
            )
            return "已提交报告。"
        if job.body == "模拟查先例和核对样本":
            papers = use("search_literature", terms=["observatory"])
            use("search_literature", terms=["unlisted-argument"])
            ids = [s["id"] for s in papers["scope"] if s["name"].endswith(".csv")]
            table = use(
                "inspect_tables", ids=ids, keys=["id", "visit"], measurements=["score"], missing=["NA"]
            )
            if "record_finding" in job.tools:
                deliver(
                    "record_finding",
                    "先例只提供摘要。",
                    kind="finding",
                    receipt=papers["receipt"],
                    hit=1,
                )
                deliver(
                    "record_finding",
                    "有编号对齐但结果缺失。",
                    kind="counterexample",
                    receipt=table["receipt"],
                    limits="不能比较全部样本。",
                    next_step="请核对缺失值。",
                )
            return f"数值齐全的记录有 {table['measurements']['finite_keys']} 组。"

        data = job.team["data"]
        kind = data["kind"]
        if study := data.get("study"):
            if study["role"] == "investigator":
                deliver(
                    "submit_result",
                    "核对合成表后发现，样本来源可能重叠。",
                    task_id=data["task_id"],
                    limitations="不能判断数据来源是否独立。",
                    takeaway="来源仍需核对。",
                )
            elif study["role"] == "reviewer":
                deliver(
                    "reply_message",
                    "应另找独立样本复验。",
                    message_id=study["message_id"],
                    stance="revise",
                    takeaway="需要独立验证。",
                )
            elif study["step"] == "choose":
                for peer in use("list_members")["members"][:2]:
                    deliver("assign_task", "请按职责调查并提供反例。", member_id=peer["address"])
            elif study["step"] == "discuss":
                peers = [p["address"] for p in use("list_members")["members"]][: study["max_reviewers"]]
                deliver(
                    "discuss_plan",
                    "拟用已有样本验证，请检查来源重叠。",
                    member_ids=peers,
                    reason="样本重复会影响结论。",
                )
            elif study["step"] == "waiting":
                return "等待其他成员提交结果。"
            else:
                actions = [
                    {"reply_id": p["reply_id"], "action": "change", "reason": "改用独立样本作为验证集。"}
                    for p in study["opinions"]
                ]
                deliver(
                    "submit_report",
                    "建议用不同样本验证。仅作设计建议。",
                    review_actions=actions,
                    takeaway="保留独立验证集。",
                    limitations="尚无验证样本。",
                )
            return "已处理。"
        if kind == "brief" and job.body == "核对工作簿的编号":
            writer = next(p for p in use("list_members")["members"] if "read_artifact" not in p["tools"])
            deliver("assign_task", "提交工作簿", member_id=writer["id"])
            return "已分配任务。"
        if kind == "assign_task" and job.body == "提交工作簿":
            path = workspace(job.paths, job.session) / "outputs" / "台账.xlsx"
            path.write_bytes(archive(BOOK))
            deliver("submit_result", "工作簿已提交", task_id=data["task_id"], files=[path.name])
            return "已提交工作簿。"
        if kind == "assign_task" and data.get("review_required") and data.get("file_scope"):
            sheet = use("read_artifact", id=data["files"][0]["id"])
            assert sheet["scope"] == data["file_scope"] and "B3\t001" in sheet["text"]
            deliver("submit_result", "编号为 001", task_id=data["task_id"], verdict="verified")
            return "已核对编号。"
        if kind == "submit_result" and (data.get("review") or {}).get("scope"):
            deliver("submit_report", "编号 001 已核对，未验证计算结果。")
            return "已汇报。"
        if kind == "brief" and job.body == "模拟专题会商":
            peers = use("list_members")["members"]
            # Reproduce the observed burst: neither worker is available until
            # both responses have been committed, so the lead wakes just once.
            self.returned = threading.Barrier(2, timeout=8)
            question = (
                "是否建议共用结果？\n请核对样本、\n版本、\n时间、\n入组条件、\n台站覆盖和测量单位。"
            )
            deliver("convene", question, member_ids=[p["address"] for p in peers])
            return "已请两位成员分别答复。"
        if kind == "send_message" and data.get("discussion"):
            facts = []
            if "search_literature" in job.tools:
                self.uncited = use("search_literature", terms=["Observatory"])["receipt"]
            if "inspect_tables" in job.tools:
                facts.append(
                    {"label": "第二条读数", "source": job.materials[0], "column": "score", "rows": [2]}
                )
                checked = use(
                    "inspect_tables",
                    ids=job.materials,
                    keys=["id", "visit"],
                    measurements=["score"],
                    missing=["NA"],
                )
            view = (
                "只有题录和模拟研究摘要，需补全文。\n" + "仍需核对观测条件。\n" * 24 + "**最后一条限制**"
                if job.member["role"] == "文献"
                else f"有一组访视不能配对。对表回执 `{checked['receipt']}`"
                + "，第二条读数为 {{第二条读数}}"
            )
            deliver("reply_message", view, message_id=data["message_id"], facts=facts)
            self.returned.wait()
            return "已提交会商意见。"
        if kind == "reply_message" and data.get("discussions"):
            if any(r["status"] != "delivered" for r in data["discussions"][0]["responses"]):
                return "等待另一份意见。"
            answers = data["discussions"][0]["responses"]
            refs = "、".join(f"`{a['reply_id']}`" for a in answers)
            sample = next(a["preview"] for a in answers if "对表回执" in a["preview"])
            # Include a real but uncited receipt, a link and a code fence as negative controls.
            deliver(
                "submit_report",
                f"两项限制尚未排除，暂不共用。见 {refs}。\n\n"
                "其他成员核对的第二条读数为 {{第二条读数}}。\n\n"
                "| 先例与原件 | 对齐依据 | 对判断的影响 |\n| --- | --- | --- |\n"
                f"| `10.0000/mock.clock.a`，仅有模拟研究摘要 | {sample} | "
                "未见同一访视的有效读数，现阶段不能把数据合并。 |\n\n"
                "| 表 | 样本数 | 缺失数 |\n| --- | ---: | ---: |\n| 甲 | 2 | 0 |\n\n"
                f"未引用 `{self.uncited}`。\n\n[`{answers[0]['reply_id']}`](https://example.invalid)\n\n"
                f"```\n{answers[1]['reply_id']}\n```",
            )
            return "正式报告已提交。"
        if (
            kind == "follow_up"
            and data.get("research_goal")
            and any(p["kind"] == "request_decision" for p in data["pending"])
        ):
            return "已收到新目标，仍需研究者答复。"
        if kind == "brief" and job.body == "模拟口头答复":
            peer = use("list_members")["members"][0]
            deliver("assign_task", "仅口头答复", member_id=peer["id"])
            return "已分配任务。"
        if kind == "assign_task" and job.body == "仅口头答复":
            return "本轮完成，尚未提交。"
        if kind == "supervision" and data["reason"] == "missing_return":
            task = next(p["id"] for p in data["pending"] if p.get("can_remind"))
            deliver("remind_task", "请提交原表和合计。", task_id=task)
            return "已催交。"
        if kind == "reminder":
            write_output("测量.csv", "value\n10\n20\n")
            deliver(
                "submit_result",
                "合计={{合计}}",
                task_id=data["in_reply_to"]["id"],
                files=["测量.csv"],
                facts=[{"label": "合计", "source": "测量.csv", "column": "value", "op": "sum"}],
            )
            return "已提交测量值。"
        if kind == "submit_result" and job.body == "合计=30":
            rejected = handle(
                job.path,
                job.ticket,
                "tools/call",
                {"name": "submit_report", "arguments": {"request_id": new_id(), "body": "合计=300"}},
            )
            assert "数字冲突" in json.loads(rejected["content"][0]["text"])["error"]
            deliver("submit_report", "样本合计={{合计}}。", limitations="校准记录待补，暂缓外推。")
            return "已更正合计并注明限制。"
        if kind == "follow_up" and job.body == "请提交任务结果":
            deliver("submit_result", "已按要求补交结果。", task_id=data["in_reply_to"]["id"])
            return "已补交。"
        if kind == "brief" and job.body == "同名分批交付":
            writer = use("list_members")["members"][0]
            deliver("assign_task", "第一批", member_id=writer["id"], expected_files=["scores.csv"])
            return "已分派第一批。"
        if kind == "assign_task" and job.body == "第一批":
            write_output("trial.py", "print(7)")
            write_output("scores.csv", "total\n6\n")
            deliver(
                "submit_result", "第一批采样", task_id=data["task_id"], files=["trial.py", "scores.csv"]
            )
            return "第一批文件已提交。"
        if kind == "assign_task" and job.body == "第二批":
            deliver("submit_result", "第二批文件不齐", task_id=data["task_id"])
            return "第二批只提交了文字说明。"
        if kind == "assign_task" and data.get("review_required") and "replay_python" in job.tools:
            for f in data["files"]:
                use("read_artifact", id=f["id"])

            def different(paths, folder, script, tick):
                (folder / "outputs" / "scores.csv").write_bytes(b"total\n7\n")
                return {"exit_code": 0, "stdout": "", "stderr": ""}

            with (
                patch.dict(os.environ, SPUR_EXEC_HOME=str(job.paths.codex)),
                patch("spur.experiments.execute", different),
            ):
                use(
                    "replay_python",
                    task_id=data["task_id"],
                    artifact_id=data["files"][0]["id"],
                    request_id="run",
                )
            deliver("submit_result", "复核人判断通过", task_id=data["task_id"], verdict="verified")
            return "已提交意见。"
        if kind == "submit_result" and job.body == "复核人判断通过":
            writer = use("list_members")["members"][0]
            deliver("assign_task", "第二批", member_id=writer["id"], expected_files=["scores.csv"])
            return "已分派第二批。"
        if kind == "brief" and job.body == "模拟委派失败":
            peer = use("list_members")["members"][0]
            deliver("assign_task", "本轮模拟成员失败", member_id=peer["id"])
            return "已分配任务。"
        if kind == "delivery_failure":
            deliver("submit_report", "未收到成员的结果，暂不能作出判断。")
            return "已说明限制。"
        if kind == "brief" and job.body == "合成实验与复核":
            operator = next(p for p in use("list_members")["members"] if "run_python" in p["tools"])
            deliver("assign_task", "核对合成计算", member_id=operator["id"])
            return "请已授权成员计算。"
        if kind == "assign_task" and job.body == "核对合成计算":
            folder = workspace(job.paths, job.session)
            resources.prepare_skills(job, folder)
            method = job.skills[0]
            entry = folder / ".agents" / "skills" / method["skill"] / "SKILL.md"
            assert "按编号核对" in entry.read_text("utf-8")
            write_output("trial.py", "print(sum([1,2,3]))")
            write_output("scores.csv", "total\n6\n")
            deliver(
                "submit_result",
                method["name"] + " v" + str(method["version"]),
                task_id=data["task_id"],
                files=["trial.py", "scores.csv"],
            )
            return "合成程序与表格已提交。"
        if kind == "submit_result" and data.get("files") and "request_review" in job.tools:
            peer = next(p for p in use("list_members")["members"] if "read_artifact" in p["tools"])
            deliver(
                "request_review",
                "核对指定的两个文件",
                member_id=peer["id"],
                artifact_ids=[f["id"] for f in data["files"]],
            )
            return "请另一位成员独立复核。"
        if kind == "assign_task" and data.get("review_required"):
            files = [use("read_artifact", id=f["id"]) for f in data["files"]]
            assert len(files) == 2 and "print" in files[0]["text"] and "6" in files[1]["text"]
            deliver(
                "submit_result",
                "已核对两个版本，合计为 6。",
                task_id=data["task_id"],
                verdict="verified",
            )
            return "已提交复核意见。"
        if kind == "submit_result" and data.get("review"):
            deliver("submit_report", "合成计算结果为 6，提交的两个文件均已复核。")
            return "已汇报。"
        if kind == "brief" and job.body == "模拟研究取舍":
            deliver(
                "request_decision",
                "有 113 组数值齐全，预定门槛是 114 组。先做哪一步？",
                options=[
                    {
                        "label": "沿用原判据，补查缺失记录",
                        "impact": "保留可比性，可能晚一天提交结果。",
                        "recommended": True,
                    },
                    {"label": "先报告覆盖范围", "impact": "能按时汇报，暂不能据此精简维护。"},
                ],
            )
            return "等待研究者决定。"
        if kind == "decision" and "researcher_choice" in data:
            deliver("submit_report", "收到研究决定。" + job.body)
            return "已按原授权答复。"
        if job.body == "模拟请示":
            deliver("request_decision", "当前台账还缺一条记录，可以只汇报缺口吗？")
            return "等待研究者决定。"
        if kind == "brief":
            people = use("list_members")["members"]
            if people:
                deliver("assign_task", "请独立检查是否满足比较条件。", member_id=people[0]["id"])
                return "已委托独立复核。"
        if kind == "assign_task" and "send_message" in job.tools:
            contacts = [p for p in use("list_members")["members"] if not p["lead"]]
            if contacts:
                deliver("send_message", "导出记录完整吗？", member_id=contacts[0]["id"])
                return "已询问台账维护人。"
        if kind == "send_message":
            deliver("reply_message", "已导出 47 条，Q48 仍在等待。", message_id=data["message_id"])
            return "已答复。"
        if "submit_report" in job.tools:
            deliver("submit_report", "**先核对 Q48。** 当前导出不完整，不能把缺失记录计作答错。")
            return "已提交正式报告。"
        task = next(p["id"] for p in data["pending"] if p["kind"] == "assign_task")
        deliver("submit_result", "缺少 Q48，暂缓比较。", task_id=task)
        return "已提交意见。"


class FirstRunConnections(SimulatedConnections):
    def __init__(self, paths):
        super().__init__(paths)
        self.linked = set()

    def refresh(self, name):
        super().refresh(name)
        check = self.checks[name]
        if name not in self.linked:
            check.update(
                state="login",
                error="需要登录",
                models=[],
                python=False,
                terminal=[],
                personal_signed_in=name == "codex",
            )
        else:
            key = f"account-{name}"
            check.update(suggested=key, models=[model_option(name, key, key)])

    async def login(self, name):
        self.linked.add(name)
        self.refresh(name)
        return True


if __name__ == "__main__":
    from .mcp_fixture import local_mcp

    with tempfile.TemporaryDirectory(prefix="spur-v2-ui-") as base, local_mcp() as (mcp_port, fixture):
        paths = Paths(Path(base), Path(base) / "disabled")
        port = int(os.environ.get("SPUR_TEST_PORT", "18965"))
        ui = Path(__file__).resolve().parents[2] / "frontend" / "build" / "test"
        setup = os.environ.get("SPUR_TEST_SETUP") == "1"
        conn = FirstRunConnections(paths) if setup else SimulatedConnections(paths)
        app = simulated_app(paths, port, ui, Worker(paths, conn), defaults=setup)
        if setup:
            app.state.signin.start = conn.login

            @app.post("/api/test/disconnect/{name}")
            def disconnect(name: str):
                conn.linked.discard(name)
                conn.refresh(name)

        @app.get("/api/test/mcp")
        def fixture_info():
            return {"port": mcp_port, "marker": fixture["marker"]}

        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
