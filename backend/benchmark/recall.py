"""Offline Chinese retrieval and scope checks. No model calls or personal data."""

import argparse
import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from spur import agenda, memory, rooms
from spur.db import init, new_id, transaction
from spur.models import Room

# Pairs contrast a literal query with a paraphrase using different vocabulary.
PROBES = [
    ("文献保留检索日期和数据库名称。", "检索日期", "哪天查的论文"),
    ("缺失值不能当成零。", "缺失值", "空白如何处理"),
    ("课题只比较同一批受试者。", "受试者", "共同队列"),
    ("校准误差按随访时间分层。", "校准", "预测偏差分组"),
    ("验证集不参与调参。", "验证集", "留出样本能否训练"),
    ("反例只有摘要，先补全文。", "反例", "相反结论"),
    ("本轮参照方案为年龄与常规指标。", "常规指标", "基线模型"),
    ("先核对每个终点的事件数。", "事件数", "发生次数"),
    ("放弃没有公开代码的路线。", "公开代码", "开源实现"),
]


def run(path: Path, distractors: int):
    if path.exists():
        raise ValueError("只允许使用新测试库。")
    init(path)
    with transaction(path) as db:
        a, b = [
            rooms.save(db, Room(kind="project", title=t, goal="检验检索边界", members=[]))["id"]
            for t in ("甲", "乙")
        ]
        q, other = [
            agenda.save(db, a, agenda.Question(id=new_id(), version=0, revision=1, title=t))["id"]
            for t in ("验证", "复现")
        ]
        own = {"room_id": a, "room_revision": 1}
        scopes = [{}, own, {**own, "question_id": q}]
        refs = []
        for i, (body, _, _) in enumerate(PROBES):
            for scope in [
                scopes[i // 3],
                {**own, "question_id": other},
                {"room_id": b, "room_revision": 1},
            ]:
                note = memory.Note(id=new_id(), version=0, body=body, **scope)
                memory.save(db, note)
                if scope == scopes[i // 3]:
                    refs.append(note.id)
        for i in range(distractors):
            memory.save(db, memory.Note(id=new_id(), version=0, body=f"会议纪要附件 {i}", **own))
        for i in range(2):
            old = memory.Note(id=new_id(), version=0, body="旧判据" + str(i), **own)
            memory.save(db, old)
            memory.save(
                db,
                old.model_copy(
                    update={"version": 1, "body": "新判据" if i else old.body, "retired": not i}
                ),
            )

    elapsed = []

    def lookup(text, **scope):
        start = perf_counter()
        result = memory.search(path, memory.Search(view="available", query=text, **scope))
        elapsed.append((perf_counter() - start) * 1000)
        return [m["id"] for m in result["items"]]

    current = {"room_id": a, "question_id": q}
    exact = paraphrase = outside = 0
    for ref, (_, phrase, alt) in zip(refs, PROBES, strict=True):
        result = lookup(phrase, **current)
        exact += ref in result
        outside += len(set(result) - {ref})
        paraphrase += ref in lookup(alt, **current)
    for i, (ref, (_, phrase, _)) in enumerate(zip(refs, PROBES, strict=True)):
        if i >= 3:
            outside += int(ref in lookup(phrase, room_id=b))
        if i >= 6:
            outside += int(ref in lookup(phrase, room_id=a, question_id=other))
    old = lookup("旧判据", **current)
    return {
        "distractors": distractors,
        "phrases": len(PROBES),
        "literal_hits": exact,
        "paraphrase_hits": paraphrase,
        "outside_scope": outside,
        "obsolete_versions": len(old),
        "queries": len(elapsed),
        "median_ms": round(statistics.median(elapsed), 2),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distractors", type=int, default=2000)
    args = parser.parse_args()
    if not 0 <= args.distractors <= 20000:
        parser.error("干扰条数应为 0 到 20000")
    with tempfile.TemporaryDirectory(prefix="spur-recall-") as folder:
        score = run(Path(folder) / "bench.sqlite3", args.distractors)
    print(json.dumps(score))
    if score["outside_scope"] or score["obsolete_versions"] or score["literal_hits"] != len(PROBES):
        raise SystemExit(1)
