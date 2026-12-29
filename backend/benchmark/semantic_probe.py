"""Optional offline comparison using local MiniLM or bge-small-zh-v1.5 weights."""

import argparse
import json
import os
import time
from pathlib import Path

from .recall import PROBES

UNKNOWN = (
    "应向哪个期刊投稿",
    "本周的会议日期",
    "预算还有多少",
    "零假设是什么",
    "年龄上限是多少",
    "训练集去年的缺失比例",
    "验证集里有多少例",
    "哪位同事检查代码",
    "这篇论文的第一作者",
)
HARD = (
    "文献检索作者为示例组",
    "异常值单独复核",
    "另一个队列只用于独立验证",
    "校准曲线下周讨论",
    "模型开发分为三轮",
    "没有查到相反方向的证据",
    "参照模型不做调参",
    "入组人数要去重",
    "附录的代码已经检查",
)


def load_encoder(folder, encoder):
    # No remote model code, pickle or network fallback. The optional heavy
    # dependencies are never imported by the workbench.
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    tok = AutoTokenizer.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
    model = AutoModel.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()

    def embed(texts, *, query=False):
        if query and encoder == "bge-instruct":
            texts = ["为这个句子生成表示以用于检索相关文章：" + q for q in texts]
        parts = []
        with torch.inference_mode():
            for i in range(0, len(texts), 64):
                x = tok(
                    texts[i : i + 64], padding=True, truncation=True, max_length=128, return_tensors="pt"
                )
                out = model(**x).last_hidden_state
                if encoder == "minilm":
                    mask = x.attention_mask.unsqueeze(-1)
                    vector = (out * mask).sum(1) / mask.sum(1).clamp_min(1)
                else:
                    vector = out[:, 0]
                parts.append(torch.nn.functional.normalize(vector, dim=-1))
        return torch.cat(parts)

    return embed


def main(folder, encoder):
    import torch

    start = time.perf_counter()
    embed = load_encoder(folder, encoder)

    n = len(PROBES)
    docs = [x[0] for x in PROBES] + [f"会议纪要附件 {i}" for i in range(2000)] + list(HARD)
    qs = [x[2] for x in PROBES] + list(UNKNOWN)
    scores = embed(qs, query=True) @ embed(docs).T
    results = {
        "encoder": encoder,
        "weights": folder.name,
        "seconds": round(time.perf_counter() - start, 2),
        "queries": n,
        "unanswerable": len(UNKNOWN),
    }
    for label, limit in (("base", n + 2000), ("near_misses", len(docs))):
        values, indices = scores[:, :limit].topk(3)
        first = indices[:n, 0].eq(torch.arange(n))
        results[label] = {
            "top1": int(first.sum()),
            "top3": int((indices[:n] == torch.arange(n)[:, None]).any(1).sum()),
            "first": indices[:, 0].tolist(),
            "top_scores": [round(float(v), 4) for v in values[:, 0]],
            "ranks": [1 + int((scores[i, :limit] > scores[i, i]).sum()) for i in range(n)],
            "thresholds": {
                str(t): {
                    "correct": int((first & (values[:n, 0] >= t)).sum()),
                    "wrong": int((~first & (values[:n, 0] >= t)).sum()),
                    "false_positives": int((values[n:, 0] >= t).sum()),
                }
                for t in (0.0, 0.35, 0.5, 0.65, 0.8, 0.85, 0.9)
            },
        }
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Local snapshot including model.safetensors")
    parser.add_argument("--encoder", choices=("minilm", "bge", "bge-instruct"), default="minilm")
    args = parser.parse_args()
    main(args.folder.resolve(strict=True), args.encoder)
