"""Paired Chinese lookups in the aging-clock exercise. Offline and synthetic only."""

import argparse
import csv
import json
import tempfile
from pathlib import Path

from spur import agenda, memory, rooms
from spur.db import init, new_id, transaction
from spur.models import Room

from .semantic_probe import load_encoder


def prepare(path, pairs):
    if path.exists():
        raise ValueError("只允许使用新测试库。")
    init(path)
    with transaction(path) as db:
        project, other = [
            rooms.save(db, Room(kind="project", title=t, goal="仅用于检索验证", members=[]))["id"]
            for t in ("联合时钟", "另一课题")
        ]
        questions = {
            area: agenda.save(
                db, project, agenda.Question(id=new_id(), version=0, revision=1, title=area)
            )["id"]
            for area in dict.fromkeys(p["area"] for p in pairs)
        }
        own = dict(room_id=project, room_revision=1)
        for p in pairs:
            scope = {
                "team": {},
                "project": own,
                "question": {**own, "question_id": questions[p["area"]]},
            }[p["scope"]]
            item = memory.Note(id=new_id(), version=0, body=p["note"], **scope)
            # The other project, retired notes and prior editions contain exact
            # question text. None may reach the optional local ranker.
            decoy = memory.Note(id=new_id(), version=0, body=p["unknown"], **own)
            memory.save(db, decoy)
            memory.save(db, decoy.model_copy(update={"version": 1, "retired": True}))
            memory.save(
                db,
                memory.Note(id=new_id(), version=0, room_id=other, room_revision=1, body=p["question"]),
            )
            memory.save(db, item.model_copy(update={"body": p["question"]}))
            memory.save(db, item.model_copy(update={"version": 1}))
    return project, questions


def evaluate(path, pairs, embed=None):
    project, questions = prepare(path, pairs)
    result = dict(pairs=len(pairs), by_keyword=0, by_sentence=0, excluded_text_hits=0)
    scores = []
    for area, key in questions.items():
        probes = [p for p in pairs if p["area"] == area]
        allowed = {p["note"] for p in pairs if p["area"] == area or p["scope"] != "question"}

        def search(term="", key=key, allowed=allowed):
            form = memory.Search(view="available", room_id=project, question_id=key, query=term)
            page = memory.search(path, form)
            if page["next"] is not None:
                raise ValueError("候选超过一页。需要在排名前遍历全部页。")
            result["excluded_text_hits"] += sum(
                m["body"] not in allowed or m["version"] != 2 for m in page["items"]
            )
            return [m["body"] for m in page["items"]]

        docs = search()
        if set(docs) != allowed or len(docs) != len(allowed) or result["excluded_text_hits"]:
            raise ValueError("可用范围错误，停止排名。")
        for p in probes:
            result["by_keyword"] += p["note"] in search(p["cue"])
            result["by_sentence"] += p["note"] in search(p["question"])
            search(p["unknown"])
        if embed is None:
            continue
        queries = [p[field] for p in probes for field in ("question", "unknown")]
        values = (embed(queries, query=True) @ embed(docs).T).tolist()
        for p, yes, no in zip(probes, values[::2], values[1::2], strict=True):
            order = sorted(range(len(docs)), key=lambda j: -yes[j])
            scores.append(
                {
                    "cue": p["cue"],
                    "rank": order.index(docs.index(p["note"])) + 1,
                    "answerable_top": max(yes),
                    "unknown_top": max(no),
                    "unknown_nearest": docs[no.index(max(no))],
                }
            )
    if scores:
        result.update(summarize(scores), details=scores)
    return result


def summarize(scores):
    return {
        "top1": sum(p["rank"] == 1 for p in scores),
        "top3": sum(p["rank"] <= 3 for p in scores),
        "unknown_scores_as_high": sum(p["unknown_top"] >= p["answerable_top"] for p in scores),
        "thresholds": {
            str(t): {
                "correct": sum(p["rank"] == 1 and p["answerable_top"] >= t for p in scores),
                "wrong": sum(p["rank"] != 1 and p["answerable_top"] >= t for p in scores),
                "false_positives": sum(p["unknown_top"] >= t for p in scores),
            }
            for t in (0.5, 0.65)
        },
    }


def examples():
    with Path(__file__).with_name("clock_memory.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", help="Optional local snapshot with safetensors")
    parser.add_argument("--encoder", choices=("minilm", "bge", "bge-instruct"), default="minilm")
    args = parser.parse_args()
    model = load_encoder(args.folder.resolve(strict=True), args.encoder) if args.folder else None
    with tempfile.TemporaryDirectory(prefix="spur-clock-") as root:
        report = evaluate(Path(root) / "clock.sqlite3", examples(), model)
    if args.folder:
        report.update(encoder=args.encoder, weights=args.folder.name)
    print(json.dumps(report, ensure_ascii=False))
    if report["excluded_text_hits"] or report["by_keyword"] != report["pairs"]:
        raise SystemExit(1)
