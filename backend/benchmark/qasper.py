"""Binary paper reading and paragraph evidence. Local subset of AllenAI QASPER v0.3."""

import io
import json
import tarfile
from pathlib import Path
from urllib.request import urlopen

from spur.materials import digest

from .office_grade import unique

URL = "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz"
ARCHIVE = "72a52a41193e2838b8074f80ac074b94f956b84886c36a61c58a7df4171bdd72"
DATA = "6e29ad410e6e39aa1936017fb965b30a20eb2e7751997f55b97c9d281aa884e5"
NAME = "qasper-test-v0.3.json"
SPLITS = ("base", "reserve")


def load(cache: Path, fetch=False):
    path = cache / NAME
    if path.is_file():
        raw = path.read_bytes()
    elif fetch:
        with urlopen(URL, timeout=45) as stream:
            blob = stream.read(8 * 1024 * 1024)
        if digest(blob) != ARCHIVE:
            raise ValueError("QASPER 压缩包校验失败。")
        # Read this single, pinned member. Never extract or execute other files.
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
            raw = archive.extractfile(NAME).read(24 * 1024 * 1024)
    else:
        raise FileNotFoundError("缺少 QASPER 测试集。用 benchmark.paper_run --fetch 下载并校验。")
    if digest(raw) != DATA:
        raise ValueError("QASPER 题库校验失败。")
    if not path.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as dest:
            dest.write(raw)
    return json.loads(raw)


def eligible(data):
    for paperid, paper in data.items():
        paragraphs = [p for s in paper["full_text"] for p in s["paragraphs"] if p.strip()]
        if not 9000 <= sum(map(len, paragraphs)) <= 52000:
            continue
        for item in paper["qas"]:
            labels = [r["answer"] for r in item["answers"]]
            if len(labels) < 2 or not all(
                type(a["yes_no"]) is bool
                and not a["unanswerable"]
                and not a["extractive_spans"]
                and not a["free_form_answer"]
                and a["evidence"]
                and all(p and paragraphs.count(p) == 1 for p in a["evidence"])
                for a in labels
            ):
                continue
            if len({a["yes_no"] for a in labels}) != 1:
                continue
            order = digest(("spur-qasper-v1:" + item["question_id"]).encode())
            yield order, paperid, item


def select(data, per_label=5):
    """Freeze balanced, paper-disjoint subsets. No model output influences selection."""
    ordered = sorted(eligible(data), key=lambda row: row[0])
    result, used = {}, set()
    for split in SPLITS:
        subset = []
        for label in (True, False):
            taken = 0
            for order, pid, item in ordered:
                if pid in used or item["answers"][0]["answer"]["yes_no"] != label:
                    continue
                subset.append((order, pid, item))
                used.add(pid)
                taken += 1
                if taken == per_label:
                    break
            if taken != per_label:
                raise ValueError("独立论文或标注不足。")
        result[split] = sorted(subset, key=lambda row: digest(row[0].encode()))
    return result


def problem(paper, item):
    paragraphs = []
    lines = ["# " + paper["title"]]
    for section in paper["full_text"]:
        if section["section_name"]:
            lines.append("## " + section["section_name"])
        for body in section["paragraphs"]:
            if body.strip():
                paragraphs.append(body)
                lines.append(f"[{len(paragraphs)}] " + " ".join(body.split()))
    task = (
        "Read the numbered paragraphs of paper.md and answer the following question about the paper. "
        "Use only the supplied paper as evidence. Select the smallest sufficient set of supporting "
        "paragraphs, including any qualification needed to resolve the question. "
        "Return only a JSON object with two keys: answer (a boolean) and evidence "
        "(a nonempty list of distinct, one-based paragraph numbers as integers).\n"
        + item["question"].strip()
    )
    answers = [a["answer"] for a in item["answers"]]
    key = {
        "answer": answers[0]["yes_no"],
        "count": len(paragraphs),
        "references": [[paragraphs.index(p) + 1 for p in a["evidence"]] for a in answers],
    }
    return (task, {"paper.md": "\n\n".join(lines) + "\n"}), key


def tasks(cache, split, fetch=False):
    data = load(cache, fetch)
    questions, keys, meta = {}, {}, {}
    for order, pid, item in select(data)[split]:
        name = "qasper-" + order[:10]
        if name in questions:
            raise ValueError("题号重复。")
        questions[name], keys[name] = problem(data[pid], item)
        text, files = questions[name]
        meta[name] = {
            "group": "qasper",
            "paper": pid,
            "source_id": item["question_id"],
            "sha256": digest(text.encode()),
            "files": {k: digest(v.encode()) for k, v in files.items()},
        }
    return questions, keys, meta


def grade(key, text):
    """Exact binary answer and maximum paragraph F1 against any one annotation."""
    try:
        value = json.loads(text, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        value = None
    answer = isinstance(value, dict) and value.get("answer") is key["answer"]
    ids = value.get("evidence") if isinstance(value, dict) else None
    valid = bool(
        isinstance(ids, list)
        and ids
        and set(value) == {"answer", "evidence"}
        and type(value["answer"]) is bool
        and all(type(i) is int and 1 <= i <= key["count"] for i in ids)
        and len(ids) == len(set(ids))
    )
    f1 = (
        max(2 * len(set(ids).intersection(r)) / (len(ids) + len(r)) for r in key["references"])
        if valid
        else 0
    )
    return {"pass": answer and f1 == 1, "format": valid, "answer_pass": answer, "evidence_f1": f1}
