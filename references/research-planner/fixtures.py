"""虚构的配对误差表。每行是一个抽象对象；无真实患者、分子、剂量或生物过程。
本文件只生成输入。不同案例共用同一份 planner.py；策略不读取案例名。
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MENU = {
    "main": "总体改善，换来源后翻转",
    "offset": "总体相同但组内抵消",
    "stable": "两个来源都改善",
    "loss": "只赢弱对照",
    "keyless": "对象编号缺失",
    "overlap": "训练与核查对象重叠",
    "awaiting": "外部材料未到",
    "paused": "只暂停扩大验证",
    "no_control": "缺少等条件对照",
    "limited": "本轮只剩三个额度单位",
    "conflict": "构成相同也会变化",
    "new_source": "出现未知来源",
    "unpaired": "外部批次重复使用原对象",
    "blind": "未获准读取合成表",
}


def make_rows(branch, n_a, n_b, case):
    """有意构造对照差异，便于检查程序是否订正判断。并不拟合任何模型。"""
    rows = []
    for i in range(n_a + n_b):
        a = i < n_a
        y = 20 + (7 * i + (3 if branch == "Y" else 1)) % 11
        sign = 1 if i % 2 else -1
        errors = {"weak": 10, "simple": 6, "full": 2 if a else 8, "neutral": 3 if a else 7}
        if case == "stable":
            errors.update(full=2 if a else 3, neutral=5)
        elif case == "offset" and branch == "Y":
            errors.update(full=5 if a else 7)
        elif case == "loss" or case == "conflict" and branch == "Y":
            errors.update(full=7 if a else 10)
        item = {
            "key": f"{branch}-{i + 1:02d}",
            "unit": f"u-{branch}-{i + 1:02d}",
            "origin": "甲" if a else "乙",
            "observed": y,
        }
        item.update({k: y + sign * v for k, v in errors.items()})
        rows.append(item)
    return rows


def example(case="main"):
    if case not in MENU:
        raise ValueError("未知案例")
    a = make_rows("X", 8, 4, case)
    b = make_rows("Y", *((8, 4) if case == "conflict" else (3, 9)), case)
    if case == "keyless":
        del a[2]["unit"]
    if case == "overlap":
        a[3]["unit"] = "u-training-02"
    if case == "awaiting":
        b = None
    if case == "no_control":
        for row in a:
            row.pop("neutral")
    if case == "new_source":
        b[-1]["origin"] = "丙"
    if case == "unpaired":
        b[5]["unit"] = a[0]["unit"]
    return {
        "question": "显式结构的可检验增益是否足以支持下一笔投入？",
        "demo_only": True,
        "policy": {
            "budget": 3 if case == "limited" else 10,
            "min_rounds": 3,
            "max_rounds": 10,
            "allowed": ["reading", "audit", "compute", "transfer"]
            if case != "blind"
            else ["reading"],
            "paused": ["transfer"] if case == "paused" else [],
            "metric": "MAE",
            "threshold": 1.0,
            "tolerance": 0.25,
            "allow_sample_diagnosis": True,
        },
        "train_units": [f"u-training-{i:02d}" for i in range(1, 9)],
        "local": a,
        "outside": b,
        "declarations": {
            "fixed_before_scores": True,
            "same_predictions_task": True,
            "matched_information": True,
            "matched_complexity": True,
            "external_not_used_for_selection": True,
        },
        "notes": "完全合成。所有声明均为测试输入，不能作为对实际数据来源的核验。",
    }


def write_examples(directory):
    p = Path(directory)
    p.mkdir(exist_ok=True, parents=True)
    for name in ("main", "stable", "loss"):
        (p / (name + ".json")).write_text(
            json.dumps(example(name), ensure_ascii=False, indent=2) + "\n", "utf-8"
        )


if __name__ == "__main__":
    write_examples(ROOT / "examples")
