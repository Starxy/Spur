"""Scope-first comparison on the same 24 paired questions as meeting_recall."""

import argparse
import json
import re
import sqlite3
import statistics
import tempfile
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path
from time import perf_counter

from spur import memory

from .meeting_recall import examples, prepare
from .semantic_probe import load_encoder

# Deliberately simple tokenizer for this probe, not a production Chinese analyzer.
PART = re.compile(r"[a-z0-9]+(?:[./_-][a-z0-9]+)*|[\u3400-\u9fff]+")


def terms(text):
    for token in PART.findall(unicodedata.normalize("NFKC", text).casefold()):
        if token.isascii() or len(token) == 1:
            yield token
        else:
            for i in range(len(token) - 1):
                yield token[i : i + 2]


def lexical(docs, queries):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("CREATE VIRTUAL TABLE passages USING fts5(tokens)")
        conn.executemany(
            "INSERT INTO passages(tokens) VALUES (?)", ((" ".join(terms(doc)),) for doc in docs)
        )
        order = []
        for query in queries:
            tokens = " OR ".join(f'"{term}"' for term in dict.fromkeys(terms(query)))
            found = (
                conn.execute(
                    "SELECT rowid-1 FROM passages WHERE passages MATCH ? ORDER BY rank, rowid", (tokens,)
                )
                if tokens
                else []
            )
            order.append([row[0] for row in found])
        return order


def fuse(words, vectors, *, limit=10, k=60):
    scores = Counter()
    for order in (words, vectors):
        for rank, item in enumerate(order[:limit], 1):
            scores[item] += 1 / (k + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))


def grade(orders, targets):
    hits = []
    for order, target in zip(orders[::2], targets, strict=True):
        hits.append(order.index(target) + 1 if target in order else None)
    return {
        "top1": hits.count(1),
        "top3": sum(r is not None and r <= 3 for r in hits),
        "target_absent": hits.count(None),
        "unknown_with_candidate": sum(bool(o) for o in orders[1::2]),
        "ranks": hits,
    }


def load_reranker(folder):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()

    def score(query, passages):
        pairs = [(query, text) for text in passages]
        with torch.inference_mode():
            batch = tokenizer(pairs, padding=True, truncation=True, max_length=256, return_tensors="pt")
            # Uncalibrated relevance logits, not the probability of support.
            return model(**batch).logits.squeeze(-1).tolist()

    return score


def rerank_cases(cases, combined, targets, score):
    orders, scores, elapsed = [], [], []
    for (docs, query), order in zip(cases, combined, strict=True):
        selected = order[:10]
        texts = [docs[i] for i in selected]
        if not orders:
            score(query, texts)
        start = perf_counter()
        values = dict(zip(selected, score(query, texts), strict=True))
        elapsed.append((perf_counter() - start) * 1000)
        orders.append(sorted(selected, key=lambda i: -values[i]))
        scores.append(max(values.values()))
    return {
        **grade(orders, targets),
        "unknown_as_high": sum(n >= y for y, n in zip(scores[::2], scores[1::2], strict=True)),
        "answerable_scores": scores[::2],
        "unknown_scores": scores[1::2],
        "median_ms": round(statistics.median(elapsed), 2),
    }


def compare(path, embed=None, score=None):
    pairs = examples()
    project, questions = prepare(path, pairs)
    targets, words, vectors, matched = [], [], [], []
    cases = []
    for area, key in questions.items():
        batch = [p for p in pairs if p["area"] == area]
        allowed = {p["note"] for p in pairs if p["scope"] != "question" or p["area"] == area}
        form = memory.Search(view="available", room_id=project, question_id=key)
        page = memory.search(path, form)
        items = page["items"]
        docs = [item["body"] for item in items]
        if (
            page["next"] is not None
            or len(docs) != len(allowed)
            or set(docs) != allowed
            or any(i["version"] != 2 for i in items)
        ):
            raise ValueError("检查授权、版本和分页后再排序。")
        # Stable ordering even when SQLite timestamp resolution produces ties.
        docs.sort()
        queries = [p[field] for p in batch for field in ("question", "unknown")]
        cases.extend((docs, q) for q in queries)
        targets.extend(docs.index(p["note"]) for p in batch)
        matched.extend(p["cue"] for p in batch)
        words.extend(lexical(docs, queries))
        if embed is not None:
            similarities = (embed(queries, query=True) @ embed(docs).T).tolist()
            vectors.extend(
                sorted(range(len(docs)), key=lambda i, row=row: -row[i]) for row in similarities
            )
    result = {"cues": matched, "lexical": grade(words, targets)}
    if vectors:
        combined = [fuse(w, v) for w, v in zip(words, vectors, strict=True)]
        result.update(dense=grade(vectors, targets), rrf=grade(combined, targets))
        if score is not None:
            result["reranked"] = rerank_cases(cases, combined, targets, score)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", help="Local encoder snapshot (optional)")
    parser.add_argument("--encoder", choices=("minilm", "bge", "bge-instruct"), default="bge")
    parser.add_argument("--reranker", type=Path, help="Optional local bge-reranker-base snapshot")
    args = parser.parse_args()
    if args.reranker and not args.folder:
        parser.error("请提供向量模型目录后再选择重排模型。")
    embed = load_encoder(args.folder.resolve(strict=True), args.encoder) if args.folder else None
    score = load_reranker(args.reranker.resolve(strict=True)) if args.reranker else None
    with tempfile.TemporaryDirectory(prefix="spur-hybrid-") as folder:
        report = compare(Path(folder) / "trial.sqlite3", embed, score)
    if embed is not None:
        report.update(encoder=args.encoder, weights=args.folder.name)
    if score is not None:
        report["reranker"] = args.reranker.name
    print(json.dumps(report, ensure_ascii=False))
