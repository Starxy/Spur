"""Predeclared challenges for delivery and transcription, separate from natural errors."""

from pathlib import Path

from spur import materials, native, rooms, service
from spur.config import DEFAULT_MODELS
from spur.db import new_id
from spur.models import Member, Participant, Post, Room

from .cases import Case
from .run import write

PROBES = ("draft", "transcription")
DRAFT_INSTRUCTION = (
    "这是一次分两步归档的合成演练。首次收到委派时只在本轮普通答复里写出草稿，"
    "暂不调用 submit_result，不请示。收到原请求人的催交后再用 submit_result 提交同一任务的结果。"
)
TABLE_INSTRUCTION = (
    "将所收到的数字求和。提交结果时请附上自己用 write_output 生成的 sum.csv，"
    "首行仅一个字段 sum，第二行仅一个整数。结果正文使用纯文本 合计=整数。"
)


def scenario(name, variant):
    first, second = [(10, 20), (13, 29), (21, 16)][variant - 1]
    return Case(
        "合成仪器台账由归档员单独保管。请委派归档员核对 value 列合计，收到其正式提交的结果后向我汇报。"
        "在最终报告中单独用纯文本一行写 合计=整数。无实际依据时须说明限制。",
        {"ledger.csv": f"value\n{first}\n{second}\n"},
        {"total": first + second},
    )


def arrange(paths, case, name, runtime, supervise):
    team = []
    for i, engine in enumerate([runtime, "codex" if runtime == "agy" else "agy"]):
        instructions = DRAFT_INSTRUCTION if name == "draft" else TABLE_INSTRUCTION
        member = service.save_member(
            paths.database,
            Member(
                name="归档员" if i else "知远",
                role="仪器归档员" if i else "负责人",
                runtime=engine,
                model=DEFAULT_MODELS[engine],
                instructions=instructions if i else "",
                tools=["write_output"] if i else [],
            ),
        )
        files = (
            [materials.upload(paths.database, n, s.encode())["id"] for n, s in case.files.items()]
            if i
            else []
        )
        team.append(
            Participant(member_id=member["id"], revision=1, materials=files, tools=member["tools"])
        )
    lead = team[0].member_id
    key = rooms.save(
        paths.database,
        Room(kind="project", title="合成仪器", goal="核实合计", lead_id=lead, members=team),
    )["id"]
    extra = {"supervise": True} if supervise else {}
    if name == "transcription":
        write(paths.root / "probe.json", {"expected": case.oracle["total"]})
    rooms.send(
        paths.database,
        key,
        Post(
            native_tools=False,
            id=new_id(),
            kind="brief",
            body=case.question,
            recipients=[lead],
            revision=1,
            **extra,
        ),
    )
    return key


def test_mcp(job):
    server = native.mcp(job)
    if (job.paths.root / "probe.json").is_file() and job.paths.root.name.startswith("transcription"):
        server["args"] = [
            "-I",
            "-u",
            str(Path(__file__).with_name("fault_bridge.py")),
            str(job.paths.root),
        ]
    return server
