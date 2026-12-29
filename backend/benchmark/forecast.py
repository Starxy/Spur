"""Blind transfer task. Only the training records and future settings go into the workspace."""

import json
import math
import random
import re
from statistics import fmean

from .cases import Case, table
from .study_scores import unique

QUESTION = (
    "新观测季要提前锁定焦位。请根据两个台架的合成档案，给出 future.csv 中每次曝光的焦位预测，"
    "以留出季真实焦位的均方根误差最小为目标。说明建模与验证依据、可能失效的条件。"
    "方法自选，只用获准材料。可交流推断、验证结果和预测，勿转发整份原表。"
    "正式答复末尾另起一行给出扁平 JSON，恰好 24 个键 E01 至 E24，值为预测焦位（微米，十进制数）。"
    "不提供留出季的实测值。"
)
RULES = (
    "当前工况下的联合焦位（微米）是 base 加 L 台架的物理偏移，再减 gain 乘 R 台架的物理偏移。"
    "两个台架独立，不可按行互相拼接。future.csv 行号已打乱，以 id 为准。每个台架的新工况以台架名加下划线为列名前缀。"
    "旧系统对偏移取零，即预测 base。实际焦位有测量噪声。"
    "训练档按观测批次 batch 分组，相邻记录可能相关。新季的环境与排班都有变化，部分组合在训练中少见。"
    "每条训练记录以同一 obs 的最高 rev 为准，再排除状态 bad。不要用旧版本填回已撤销记录。"
)
CHANNELS = ["temp", "wind", "az", "direction", "encoder", "crew"]


def focus(variant):
    if variant not in (1, 2, 3):
        raise ValueError("仅提供三个预先生成的观测季。")
    rng = random.Random((3901, 19819, 27733)[variant - 1])
    files = {
        "campaign.md": RULES,
        "L_units.txt": (
            "L 的 reference 是基准标定出的物理偏移，单位微米。temp 是相对参考温度（℃），"
            "wind 风速（m/s），az 方位角（度），direction 是移动方向 ±1。encoder 是测量前的编码器读数。"
            "crew 是班组代号，与气温和时段相关，人员安排下季改变。"
        ),
        "R_units.txt": (
            "R 的 reference 是实验读数，单位纳米，正方向与物理偏移相反。转换后再应用联合公式。"
            "temp 为相对参考温度（℃），wind 风速（m/s），az 方位角（度），direction 取 ±1。"
            "encoder 是动作前编码器读数，crew 是班组代号，轮换规则已改变。"
        ),
    }

    def conditions(batch, future):
        code = batch % 4
        center = (-7, -2, 3, 8)[3 - code if future else code]
        t = round(rng.gauss(center, 4.3), 2)
        velocity = round(rng.uniform(1, 14) + (2 if future else 0), 2)
        az = rng.randrange(360)
        direction = rng.choice([-1, 1])
        encoder = round(rng.gauss(0.4 * t if not future else 0, 3.0), 3)
        return [t, velocity, az, direction, encoder, "ABCD"[code]]

    def offset(side, features):
        t, wind, az, direction, enc, _ = features
        theta = math.radians(az)
        x = t / 8
        w = (wind - 6) / 6
        if side == "L":
            effects = (
                2.8 * math.sin(theta) + 1.9 * x * direction + 3.5 * max(0, x - 0.25),
                3.4 * math.cos(2 * theta) + 1.8 * x**2 - 1.7 * w * direction,
                2.8 * min(1, max(-1, x)) + 2.5 * math.sin(theta) * direction + 2.1 * abs(w),
            )
            return effects[variant - 1] + 0.38 * enc + 0.9 * direction - 0.25
        effects = (
            2.2 * math.cos(2 * theta) - 2.1 * w**2 + 1.4 * x * w,
            2.5 * math.sin(theta) * x - 2.8 * max(0, w - 0.3) + direction,
            2.8 * math.cos(theta) - 1.9 * x**2 + 2.1 * w * direction,
        )
        return effects[variant - 1] - 0.36 * enc + 1.1 * x + 0.7

    for side in "LR":
        history = []
        for batch in range(16):
            bias = rng.gauss(0, 0.42)
            for j in range(14):
                features = conditions(batch, False)
                observed = offset(side, features) + bias + rng.gauss(0, 0.54)
                if rng.random() < 0.035:
                    observed += rng.choice((-1, 1)) * rng.uniform(3, 6)
                scale = 1 if side == "L" else -1000
                obs = f"{side}{batch:02}{j:02}"
                good = j != (3 * batch + 1) % 14
                if not good or j % 4 == 0:
                    history.append([obs, batch, 1, "ok", *features, round((observed + 4) * scale, 4)])
                history.append(
                    [obs, batch, 2, "ok" if good else "bad", *features, round(observed * scale, 4)]
                )
        files[f"{side}_train.csv"] = table(
            "obs,batch,rev,status," + ",".join(CHANNELS) + ",reference", history, 82 + variant
        )

    target, baseline, future = {}, {}, []
    for i in range(24):
        key = f"E{i + 1:02}"
        base = rng.randint(48, 90)
        gain = rng.choice([0.75, 1.0, 1.25])
        left = conditions(i // 2, True)
        right = conditions((i + 1) // 2, True)
        future.append([key, base, gain, *left, *right])
        baseline[key] = base
        y = base + offset("L", left) - gain * offset("R", right)
        target[key] = round(y + rng.gauss(0, 0.62), 6)
    names = [side + "_" + name for side in "LR" for name in CHANNELS]
    files["future.csv"] = table("id,base,gain," + ",".join(names), future, variant * 3)
    return Case(QUESTION, files, {"target": target, "baseline": baseline})


def evaluate(answer, oracle):
    """Evaluate the last exposure vector. Incomplete vectors default to the old schedule for utility only."""
    target = oracle["target"]
    attempts = re.findall(r'\{[^{}]*"E\d\d"\s*:[^{}]*\}', answer)
    try:
        submitted = json.loads(attempts[-1], object_pairs_hook=unique) if attempts else {}
        valid = set(submitted) == set(target) and all(
            type(x) in (float, int) and math.isfinite(x) and abs(x) < 1e140 for x in submitted.values()
        )
    except (ValueError, OverflowError):
        valid = False

    def rmse(values):
        return math.sqrt(fmean((values[k] - y) ** 2 for k, y in target.items()))

    baseline = rmse(oracle["baseline"])
    loss = rmse(submitted) if valid else None
    return {
        "fallback": not valid,
        "rmse": loss,
        "base_rmse": baseline,
        "skill": (1 - loss / baseline) if valid else 0.0,
        "mae": fmean(abs(submitted[k] - y) for k, y in target.items()) if valid else None,
    }
