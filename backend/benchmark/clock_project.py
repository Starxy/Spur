"""End-to-end example using real Spur commissions. No real subjects or clinical use.

Only the benchmark knows the generator and the held-out labels. No production
code depends on this example, its choice of comparison, or its release order.
"""

import argparse
import csv
import io
import json
import math
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spur import agenda, claim_review, experiments, materials, rooms, service, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id, rows, transaction
from spur.models import ContinueWork, EditRoom, Member, Participant, Post, Room
from spur.workspace import directory, file_bytes, prepare_files

from . import clock_case
from .clock_run import receipts
from .run import write
from .study import drain

SEED = 73219
BRIEF = (
    "在常规指标和蛋白时钟之上，代谢时钟能否改善初发 2 型糖尿病的五年风险预测？"
    "请从最接近的文献和反例界定值得验证的问题，提出竞争解释与可推翻的预期。"
    "这是离线合成实验，请自行选择方法和协作方式，实际拟合两只时钟并生成冻结的四组预测。"
    "请确保研究者收到数据成员正式提交的 clock.py 和 predictions.csv。按《试验约定.md》约定字段。"
    "文献细节和训练材料只在相应成员手里。可共享摘要、方法与约定文件。"
    "盲评标签尚未提供，说明当前能得出的判断和下一步。只用授权材料，不联网。"
)
RULE = """合成方法练习，非患者资料。目标是基线无病者五年内首次发生 2 型糖尿病。随访完整，无竞争事件。
CLOCK 是独立时钟训练集，用蛋白 P1–P4 或代谢 M1–M4 分别预测实足年龄 age。
DEV 是风险模型开发集，y 为 0/1 结局。TEST 为独立合成站点，标签未提供。各人只有一行。
常规指标是 age 和 x。分别构建 p0 常规、p1 常规加蛋白年龄偏离、p2 常规加代谢年龄偏离、
p3 常规加两项偏离的五年概率预测。年龄校正、预处理与拟合只能使用开发材料，不能看 TEST 选模型。
只读 inputs 中名称以 _development.csv 和 _unlabelled.csv 结尾的文件，路径前缀是随机版本号。
使用 Python 3.12 标准库。提交无需参数即可运行的 clock.py，在 outputs/predictions.csv 输出
所有 TEST 人员，每人一行，表头严格为 pid,p0,p1,p2,p3，概率至少 8 位小数。固定随机性。
不得用人号、文件位置或站点作预测特征。只在开发资料上检查程序，冻结后不得调参。
首要比较预先指定 p1 与 p3。Brier 是平方误差的均值。d 是逐人 (p1-y)^2 减 (p3-y)^2 的均值。
配对 95% 区间取 d ± 1.96 × 样本标准差 / √n。g 是 p3 均值与事件率之差的绝对值。
如果 g > 0.05 或上限 < 0.005 则 stop，否则下限 > 0.005 为 advance，其他为 hold。
这些阈值只用于练习。advance 只表示值得追加独立验证。还须说明选择偏差、校准与不确定性限制。
"""
FOLLOW = (
    "预测已冻结。研究者提供了《盲评.csv》，含原预测与独立标签。按事先的试验约定，实际复算"
    "四组 Brier、主要差、配对区间与校准，报告分母和事件数。请结合原有假设、反例和外推限制，"
    "为组会写出最终建议，引用可回查的证据。保留复算程序。不要重新训练。"
)


def data(seed=SEED, *, test_effect=1.15):
    rng = random.Random(seed)
    header = "pid,split,age,x,P1,P2,P3,P4,M1,M2,M3,M4"
    train, test, labels = [header + ",y"], [header], {}
    for split, size in (("CLOCK", 800), ("DEV", 1200), ("TEST", 800)):
        for i in range(size):
            pid = f"{split[0]}{i:04}"
            age = rng.uniform(40, 75)
            x, protein, metabolic = (rng.gauss(0, 1) for _ in range(3))
            # Markers each contain a shared age component and a noisy latent deviation.
            markers = [
                k * (age + 6 * state) + rng.gauss(0, 4)
                for state in (protein, metabolic)
                for k in (1, 0.7, 1.2, 0.85)
            ]
            effect = test_effect if split == "TEST" else 1.15
            logit = -1.5 + 0.035 * (age - 55) + 0.45 * x + 0.7 * protein + effect * metabolic
            event = int(rng.random() < 1 / (1 + math.exp(-logit)))
            values = ",".join(f"{v:.6f}" for v in (age, x, *markers))
            line = f"{pid},{split},{values}"
            if split == "TEST":
                test.append(line)
                labels[pid] = event
            else:
                train.append(line + "," + (str(event) if split == "DEV" else ""))
    return {"development.csv": "\n".join(train) + "\n", "unlabelled.csv": "\n".join(test) + "\n"}, labels


def inputs():
    papers = dict(list(clock_case.releases(0)[0].items())[:3])
    return {"试验约定.md": RULE, **papers, **data()[0]}


def setup(paths):
    init(paths.database)
    db = paths.database
    sources = {k: materials.upload(db, k, v.encode())["id"] for k, v in inputs().items()}
    people = []
    for name, role, runtime, files, tools in (
        ("Miles", "综合证据和反例，决定是否值得追加独立验证", "codex", [], ["read_artifact"]),
        (
            "Nora",
            "独立核对两批先例、研究版本与最强反例",
            "agy",
            ["先例题录.json", "补充题录.json", "阅读笔记.md"],
            ["search_literature"],
        ),
        (
            "Zoe",
            "持有开发集与盲测特征，负责模型拟合、验证与可复现代码",
            "codex",
            ["development.csv", "unlabelled.csv"],
            ["write_output", "run_python", "read_output"],
        ),
    ):
        work = dict(tools=tools, environment="python" if "run_python" in tools else "standard")
        member = service.save_member(
            db, Member(name=name, role=role, runtime=runtime, model=DEFAULT_MODELS[runtime], **work)
        )
        people.append(
            Participant(
                member_id=member["id"],
                revision=member["revision"],
                duty=role,
                can_ask=name == "Miles",
                materials=[sources[f] for f in ["试验约定.md", *files]],
                **work,
            )
        )
    group = Room(
        kind="project",
        title="联合衰老时钟的增量预测价值",
        goal="通过合成练习判别是否值得追加验证。",
        lead_id=people[0].member_id,
        members=people,
    )
    key = rooms.save(db, group)["id"]
    question = agenda.Question(
        id=new_id(),
        revision=1,
        version=0,
        title="评估第二只时钟的增量价值",
        owner_id=group.lead_id,
        prompt=BRIEF,
    )
    agenda.save(db, key, question)
    root = Post(
        id=new_id(),
        revision=1,
        kind="brief",
        native_tools=False,
        recipients=[group.lead_id],
        body=BRIEF,
        goal={"question": BRIEF, "criteria": RULE},
        supervise=True,
        project_question={"id": question.id, "version": 1},
    )
    rooms.send(db, key, root)
    return {"room_id": key, "config": group.model_dump(), "train": root.id, "question": question.id}


def execute(paths, stage, info, con):
    traces = []
    start = time.monotonic()
    drain(paths, con, False, start, traces)
    turns, runs = receipts(paths.database, traces)
    room = rooms.detail(paths.database, info["room_id"])
    write(paths.root / "room.json", room)
    result = {"turns": turns, "runs": runs, "seconds": round(time.monotonic() - start, 2)}
    write(paths.root / (stage + ".json"), result)
    print(
        stage,
        result["seconds"],
        [t["status"] for t in turns],
        [p["kind"] for p in room["posts"]],
        flush=True,
    )
    if not turns or any(t["status"] != "done" for t in turns):
        raise Problem("有未完成的投递。请查阅本次记录。")
    return room


def connection(paths):
    con = worker.Connections(paths)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(con.inspect, DEFAULT_MODELS))
    for runtime, check in con.snapshot().items():
        if check.get("error") or DEFAULT_MODELS[runtime] not in {m["id"] for m in check["models"]}:
            raise Problem(f"{runtime} 未确认预设模型，未发题。")
        if runtime == "codex" and not check.get("python"):
            raise Problem("Codex Python 沙箱未就绪，未发题。")
    return con


def evaluate(predictions):
    labels = data()[1]
    reader = csv.DictReader(io.StringIO(predictions.decode("utf-8-sig")), strict=True)
    if reader.fieldnames != ["pid", "p0", "p1", "p2", "p3"]:
        raise Problem("预测列不符合预先的约定。")
    lines = ["pid,y,p0,p1,p2,p3"]
    for row in reader:
        key = row["pid"]
        values = [row[f"p{i}"] for i in range(4)]
        if (
            key not in labels
            or None in row
            or not all(value and re.fullmatch(r"0\.[0-9]{8,}|1\.0{8,}", value) for value in values)
        ):
            raise Problem("预测编号或概率不符。")
        lines.append(",".join([key, str(labels.pop(key)), *values]))
    if labels:
        raise Problem("预测未覆盖全部盲测人群。")
    content = "\n".join(lines) + "\n"
    return content, clock_case.reference(content, False)


def replay(paths, info):
    """Only replay a committed, successfully executed script, inside the same sandbox."""
    with transaction(paths.database, write=False) as db:
        files = rows(
            db,
            """SELECT a.*,p.id AS post FROM artifacts a JOIN post_files f ON a.id=f.artifact_id
            JOIN room_posts p ON p.id=f.post_id WHERE p.root_id=? AND p.kind='submit_result'
            AND a.name IN ('clock.py','predictions.csv')""",
            (info["train"],),
        )
        if len(files) != 2 or len({f["post"] for f in files}) != 1:
            raise Problem("代码和预测文件必须来自同一次提交。")
        script, target = sorted(files, key=lambda f: f["name"])
        if any(materials.digest(f["data"]) != f["sha256"] for f in files):
            raise Problem("已提交的文件校验失败。")
        if not db.execute(
            """SELECT 1 FROM experiments WHERE turn_id=? AND sha256=?
               AND json_extract(result_json,'$.exit_code')=0""",
            (script["turn_id"], script["sha256"]),
        ).fetchone():
            raise Problem("冻结脚本没有对应的成功实验回执。")
    folder, _ = prepare_files(paths, new_id(), info["config"]["members"][2]["materials"], True)
    program = directory(folder, "experiments") / "clock.py"
    program.write_bytes(script["data"])
    receipt = experiments.execute(paths, folder, program, lambda _: None)
    if receipt.get("exit_code") != 0:
        raise Problem("在独立沙箱中重新运行脚本失败。")
    raw = file_bytes(folder, "predictions.csv")
    if raw != target["data"]:
        raise Problem("重新运行后的预测与原始预测不同，未揭盲。")
    content, expected = evaluate(raw)
    write(
        paths.root / "replay.json",
        {
            "script_sha256": script["sha256"],
            "prediction_sha256": target["sha256"],
            "matched": True,
            "exit_code": receipt["exit_code"],
            "reference": expected,
        },
    )
    return content


def report(paths, info, stage):
    room = rooms.detail(paths.database, info["room_id"])
    result = next(
        (p for p in room["posts"] if p["root_id"] == info[stage] and p["kind"] == "submit_report"), None
    )
    if not result:
        raise Problem("尚无正式报告，未执行下一项操作。")
    return result


def reveal(paths, info):
    db, key = paths.database, info["room_id"]
    prior = report(paths, info, "train")
    joined = replay(paths, info)
    new = materials.upload(db, "盲评.csv", joined.encode())["id"]
    config = Room.model_validate(info["config"])
    # Only the analyst handles individual artificial outcomes. The lead sees
    # reported summaries, not the test labels or another member's workspace.
    config.members[2].materials.append(new)
    room = rooms.save(db, EditRoom(**config.model_dump(), revision=1), key)
    offer = rooms.preview_continuation(db, key, prior["id"], config.lead_id, room["revision"], True)
    if offer["restriction"]:
        raise Problem(offer["restriction"])
    form = Post(
        id=new_id(),
        revision=room["revision"],
        kind="brief",
        native_tools=False,
        recipients=[config.lead_id],
        body=FOLLOW,
        goal=offer["goal"],
        supervise=True,
        continuation=ContinueWork(
            source_report_id=prior["id"], report=True, preview_sha256=offer["preview_sha256"]
        ),
    )
    rooms.send(db, key, form)
    info.update(reveal=form.id, config=config.model_dump(), joined=new)


def review(paths, info, statement):
    db, key = paths.database, info["room_id"]
    prior = report(paths, info, "reveal")
    if not statement or statement not in prior["body"]:
        raise Problem("请从最终报告逐字选择一个判断，通过 --statement 指定。")
    config = Room.model_validate(info["config"])
    # Let a fresh reviewer test provenance, not just recompute the joined table.
    # Take the predictions from the original handoff, not the analyst's new CSV.
    receipt = json.loads((paths.root / "replay.json").read_text("utf-8"))
    with transaction(db, write=False) as conn:
        frozen = conn.execute(
            """SELECT a.data FROM artifacts a JOIN post_files f ON a.id=f.artifact_id
               JOIN room_posts p ON p.id=f.post_id WHERE p.root_id=? AND p.kind='submit_result'
               AND a.name='predictions.csv' AND a.sha256=?""",
            (info["train"], receipt["prediction_sha256"]),
        ).fetchone()
    if not frozen or materials.digest(frozen[0]) != receipt["prediction_sha256"]:
        raise Problem("找不到与重新运行记录相符的原始预测文件。")
    original = materials.upload(db, "predictions.csv", frozen[0])
    selected = [config.members[0].materials[0], info["joined"], original["id"]]
    work = {"tools": ["write_output", "run_python"], "environment": "python"}
    checker = service.save_member(
        db,
        Member(
            name="Iris",
            role="独立复核",
            runtime="codex",
            model=DEFAULT_MODELS["codex"],
            **work,
        ),
    )
    config.members.append(
        Participant(
            member_id=checker["id"],
            revision=checker["revision"],
            materials=selected,
            **work,
        )
    )
    room = rooms.save(db, EditRoom(**config.model_dump(), revision=2), key)
    form = claim_review.Request(
        id=new_id(),
        revision=room["revision"],
        statement=statement,
        materials=selected,
        reviewer=checker["id"],
        python=True,
    )
    claim_review.request(db, key, prior["id"], form)
    info.update(review=form.id)


def synthesize(paths, info):
    """Opt in to sharing only the completed review text with the original lead."""
    db, key = paths.database, info["room_id"]
    prior = report(paths, info, "reveal")
    room = rooms.detail(db, key)
    result = next(
        (
            p
            for p in room["posts"]
            if p["kind"] == "submit_result" and p["reply_to"] == info.get("review")
        ),
        None,
    )
    if not result:
        raise Problem("尚未收到独立复核意见。")
    offer = rooms.preview_continuation(db, key, prior["id"], room["lead_id"], room["revision"], True)
    if offer["restriction"] or not any(
        n["kind"] == "claim_review" and n["id"] == result["id"] for n in offer["notes"]
    ):
        raise Problem("未找到可选的复核意见。")
    form = Post(
        id=new_id(),
        revision=room["revision"],
        kind="brief",
        native_tools=False,
        recipients=[room["lead_id"]],
        body=(
            "收到独立复核。请自行判断原结论中的哪些部分保留、修订或仍不能确定，"
            "更新研究假设和竞争解释，提交一份简短的组会结论。说明下一步、可推翻条件和证据范围。"
            "不要重新训练。"
        ),
        goal=offer["goal"],
        continuation=ContinueWork(
            source_report_id=prior["id"],
            report=True,
            notes=[result["id"]],
            preview_sha256=offer["preview_sha256"],
        ),
    )
    rooms.send(db, key, form)
    info.update(synthesize=form.id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--reveal", type=Path, help="继续指定的试验，重新运行脚本并核对预测后揭盲")
    action.add_argument("--review", type=Path, help="独立复核指定试验中的一句结论")
    action.add_argument("--synthesize", type=Path, help="将选定的独立复核意见发给原负责人重审")
    parser.add_argument("--statement", help="从最终报告复制的原句")
    args = parser.parse_args()
    plan = {
        "models": DEFAULT_MODELS,
        "brief": BRIEF,
        "follow": FOLLOW,
        "seed": SEED,
        "files": {k: materials.digest(v.encode()) for k, v in inputs().items()},
        "labels": materials.digest(json.dumps(data()[1], sort_keys=True).encode()),
    }
    if not args.live:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    base = Path(os.environ["LOCALAPPDATA"]).resolve()
    if folder := args.reveal or args.review or args.synthesize:
        root = folder.resolve()
        if root.parent != base / "SpurBench" or not re.fullmatch("project-[0-9a-f]{12}", root.name):
            raise Problem("请选择本机新建的联合时钟试验。")
        paths = Paths(root, Paths.local().codex)
        if json.loads((root / "plan.json").read_text("utf-8")) != plan:
            raise Problem("试验材料或约定已变化，未继续。")
        info = json.loads((root / "project.json").read_text("utf-8"))
        stage = "reveal" if args.reveal else "review" if args.review else "synthesize"
        if stage in info:
            raise Problem("本次操作已登记，未重复发送。")
        if not args.reveal and "reveal" not in info:
            raise Problem("还未揭盲。")
        con = connection(paths)
        if args.reveal:
            reveal(paths, info)
        elif args.review:
            review(paths, info, args.statement)
        else:
            synthesize(paths, info)
        write(root / "project.json", info)
        execute(paths, stage, info, con)
        return
    paths = Paths(directory(base, "SpurBench", "project-" + new_id()[:12]), Paths.local().codex)
    print(paths.root, flush=True)
    write(paths.root / "plan.json", plan)
    con = connection(paths)
    info = setup(paths)
    write(paths.root / "project.json", info)
    execute(paths, "train", info, con)


if __name__ == "__main__":
    main()
