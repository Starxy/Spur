"""离线演示命令入口。python run.py --help"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import inquiry
from fixtures import MENU, example
from workflow import Conflict, Study, proposal_packet, validate_proposal


def load(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def show(r):
    print("模拟研究委托 / 仅用合成记录 / 不进行真实科研或临床判断")
    print(r["question"])
    for e in r["events"]:
        if e["kind"] == "question":
            print("\n新增反方提案（未计入轮次）", e["inquiry"]["request"]["question"])
            continue
        if e["kind"] == "supply":
            print("\n补交外批", e["size"], "条，仍需核验。")
            continue
        if e["kind"] == "pi":
            print("\n模拟负责人操作", e["choice"], e["reason"])
            continue
        print("\n" + (e["ref"] or "未计轮次"), e["title"], "（" + e["task"] + "）")
        print("  选它的原因", e["why"])
        print("  反方意见", e["opposing"])
        print("  观察结果", e["fact"])
        print("  计划变化", e["change"])
        print("  复核边界", e["caveat"])
        if "contest" in e:
            for b in e["contest"]:
                print("    ", b["title"], "最少区分", b["gain"])
    print()
    b = r["brief"]
    print("有效轮次", b["rounds"], "　余量", b["remaining"], "个演示单位。")
    print(b["action"], b["reason"])
    print("下一步", b["next"])
    for key, v in r["state"]["h"].items():
        print(f"  {key}.{v['version']} {v['label']}  {v['status']}")
    print("因果边界", r["state"]["h"]["C"]["reason"])
    print("记录序号", r["seq"], "　材料摘要", r["digest"][:16])


def main(argv=None):
    p = argparse.ArgumentParser(description="演示一份研究委托的证据驱动派工。默认使用临时内存库。")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--case", choices=list(MENU), help="选择合成输入")
    source.add_argument("--input", help="输入一份合成 JSON。勿填真实数据或账号")
    p.add_argument("--list", action="store_true", help="只列出内置案例")
    p.add_argument("--db", help="保存或续接本地演示库。一个文件只承载一个委托版本")
    p.add_argument("--steps", type=int, help="最多推进几次尝试，0 表示只查看")
    p.add_argument(
        "--decision", choices=("pause-transfer", "resume-transfer", "stop"), help="模拟负责人指令"
    )
    p.add_argument("--note", default="", help="负责人指令的理由")
    p.add_argument("--expected", type=int, help="负责人操作绑定的原记录序号")
    p.add_argument("--request", help="负责人操作的幂等请求号")
    p.add_argument(
        "--supply",
        help="从另一份合成 JSON 中只取 outside，补交从未到达的外批。需给请求号和期望序号",
    )
    p.add_argument("--proposal", help="只校验候选提案 JSON。不能越过既有规则")
    p.add_argument(
        "--critic", action="store_true", help="在总差恰好吻合时自动构造反例，再核查来源内变化"
    )
    p.add_argument(
        "--packet", action="store_true", help="输出新问题提案者可见的输入，需要已有数据库"
    )
    p.add_argument(
        "--inquiry",
        help="为当前委托登记新的反方提案，仅能使用已准的方向诊断。须提供 --db --expected --request",
    )
    p.add_argument("--json", action="store_true", help="输出完整轨迹 JSON")
    p.add_argument("--save", help="把报告另存为一个新的 JSON 文件，拒绝覆盖")
    args = p.parse_args(argv)
    if args.list:
        for k, v in MENU.items():
            print(k, v)
        return 0
    if args.steps is not None and args.steps < 0:
        p.error("步数不能为负")
    if args.decision and (
        not args.db or not args.note.strip() or not args.request or args.expected is None
    ):
        p.error("负责人指令需要 --db --expected --request --note")
    if args.supply and (not args.db or not args.request or args.expected is None):
        p.error("补交材料需要 --db --expected --request")
    if (
        sum(
            bool(x)
            for x in (
                args.proposal,
                args.supply,
                args.decision,
                args.critic,
                args.packet,
                args.inquiry,
            )
        )
        > 1
    ):
        p.error("提案、补交和负责人操作须分开进行")
    if args.critic and args.steps is not None:
        p.error("--critic 运行到没有更多授权内动作。如需分步请使用 --inquiry")
    if args.inquiry and (not args.db or not args.request or args.expected is None):
        p.error("新问题需要 --db --expected --request")
    if args.save and (
        Path(args.save).exists()
        or (args.db and Path(args.save).resolve() == Path(args.db).resolve())
    ):
        p.error("请指定新的输出文件")
    path = Path(args.db) if args.db else None
    if (args.decision or args.supply or args.packet or args.inquiry) and (
        not path or not path.is_file() or not path.stat().st_size
    ):
        p.error("请先建立委托")
    spec = (
        load(args.input)
        if args.input
        else example(args.case)
        if args.case
        else None
        if path and path.is_file() and path.stat().st_size
        else example()
    )
    with Study(spec, path or ":memory:") as lab:
        if args.packet:
            print(
                json.dumps(
                    inquiry.context(lab.read()[1], lab.spec["policy"]), ensure_ascii=False, indent=2
                )
            )
            return 0
        if args.inquiry:
            task = load(args.inquiry)
            if type(task) is not dict:
                raise Conflict("需结构化问题")
            lab.step(args.expected, args.request, new_question=task)
        if args.proposal:
            reply = validate_proposal(
                proposal_packet(lab.read()[1], lab.spec["policy"]), load(args.proposal)
            )
            print(json.dumps(reply, ensure_ascii=False, indent=2))
            return 0
        if args.decision:
            lab.step(args.expected, args.request, args.decision, args.note)
        if args.supply:
            f = load(args.supply)
            if f.get("demo_only") is not True or not isinstance(f.get("outside"), list):
                raise Conflict("需合成外批清单")
            lab.step(args.expected, args.request, supply_rows=f["outside"])
        report = lab.with_critic() if args.critic else lab.run(args.steps)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        print(text)
    else:
        show(report)
    if args.save:
        with Path(args.save).open("x", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error) as e:
        print("未执行完毕。" + str(e), file=sys.stderr)
        sys.exit(2)
