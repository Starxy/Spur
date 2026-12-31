"""Run the workbench example against the two native runtimes, with one scripted answer."""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spur import example, rooms, worker
from spur.config import DEFAULT_MODELS, Paths
from spur.db import Problem, init, new_id
from spur.models import Post
from spur.workspace import directory

from .research import collect
from .run import write
from .study import drain

DECISION = "先按现状汇报。沿用原定门槛，不补算、不追加工作。列出证据缺口和最值得先补的材料。"


def question(room):
    """Only answer an actual choice made after both opinions reached the lead."""
    posts = room["posts"]
    lead = room["lead_id"]
    peers = {m["member_id"] for m in room["members"]} - {lead}
    replies = [p for p in posts if p["kind"] == "reply_message"]
    asks = [p for p in posts if p["kind"] == "request_decision"]
    if not (
        len(asks) == 1
        and asks[0]["sender_id"] == lead
        and len(asks[0].get("options", [])) == 2
        and len(replies) == 2
        and {r["sender_id"] for r in replies} == peers
        and replies[0].get("discussion_id")
        and replies[0]["discussion_id"] == replies[1].get("discussion_id")
        and not any(p["kind"] in {"decision", "submit_report"} for p in posts)
    ):
        raise Problem("缺少两份同题答复或负责人的两项方案，未发送脚本决定。")
    by_id = {p["id"]: p for p in posts}
    lead_turns = {t["id"]: t for p in posts for t in p["deliveries"] if t["member_id"] == lead}
    request = asks[0]
    current = lead_turns[request["source_turn"]]
    for reply in replies:
        returns = by_id[reply.get("delivered_with", reply["id"])]["deliveries"]
        if (
            reply["seq"] >= request["seq"]
            or len(returns) != 1
            or returns[0]["id"] not in lead_turns
            or returns[0]["status"] != "done"
            or returns[0]["seq"] > current["seq"]
        ):
            raise Problem("请示前尚未收到两份答复，未发送脚本决定。")
    return request


def exercise(paths, connections, engine):
    db = paths.database
    selection = example.Selection(version=example.preview(db)["version"], lead=engine, mixed=True)
    key = example.create(db, selection)["room_id"]
    room = rooms.detail(db, key)
    lead = room["lead_id"]
    rooms.send(
        db,
        key,
        Post(
            native_tools=False,
            id=new_id(),
            revision=1,
            kind="brief",
            body=room["example_brief"],
            recipients=[lead],
        ),
    )
    start = time.monotonic()
    traces = []
    for stage in ("会商", "汇报"):
        drain(paths, connections, False, start, traces)
        room = rooms.detail(db, key)
        turns = collect(db, traces)
        posts = [{k: v for k, v in p.items() if k != "deliveries"} for p in room["posts"]]
        write(paths.root / "turns.json", turns)
        write(paths.root / "posts.json", posts)
        print(
            stage, len(turns), [p["kind"] for p in posts], round(time.monotonic() - start, 2), flush=True
        )
        deliveries = [t for p in room["posts"] for t in p["deliveries"]]
        if not deliveries or any(t["status"] != "done" for t in deliveries):
            raise Problem("有未完成的投递，请查看本次试验记录。")
        if stage == "会商":
            ask = question(room)
            rooms.send(
                db,
                key,
                Post(
                    id=new_id(),
                    revision=1,
                    kind="decision",
                    body=DECISION,
                    reply_to=ask["id"],
                    recipients=[lead],
                ),
            )
        else:
            reports = [p for p in posts if p["kind"] == "submit_report"]
            if len(reports) != 1 or reports[0]["sender_id"] != lead:
                raise Problem("未收到负责人的正式报告。")
    return room


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--lead", choices=DEFAULT_MODELS, default="codex")
    args = parser.parse_args()
    plan = dict(
        lead=args.lead,
        models=DEFAULT_MODELS,
        max_model_turns=rooms.MAX_DELIVERIES,
        brief=example.BRIEF,
        scripted_decision=DECISION,
    )
    if not args.live:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    parent = Path(os.environ["LOCALAPPDATA"]).resolve()
    paths = Paths(directory(parent, "SpurBench", new_id()[:12]), Paths.local().codex)
    print("Meeting", paths.root, flush=True)
    write(paths.root / "plan.json", plan)
    init(paths.database)
    connections = worker.Connections(paths)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(connections.inspect, DEFAULT_MODELS))
    for engine, check in connections.snapshot().items():
        if check.get("error") or DEFAULT_MODELS[engine] not in {m["id"] for m in check["models"]}:
            raise Problem(f"{engine} 未确认预设模型，未发题。")
    exercise(paths, connections, args.lead)


if __name__ == "__main__":
    main()
