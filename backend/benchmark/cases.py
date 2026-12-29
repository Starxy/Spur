"""The oracle and the run plan never enter an agent's workspace."""

import csv
import io
import itertools
import random
from dataclasses import dataclass
from statistics import fmean

from spur.materials import digest


@dataclass(frozen=True)
class Case:
    question: str
    files: dict[str, str]
    oracle: dict
    update: str = ""
    additions: dict[str, str] | None = None

    def manifest(self):
        return {
            "question": self.question,
            "update": self.update,
            "files": {n: digest(v.encode()) for n, v in (self.files | (self.additions or {})).items()},
            "oracle": self.oracle,
        }


def table(header, rows, seed=927):
    rows = list(rows)
    random.Random(seed).shuffle(rows)
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows([header.split(","), *rows])
    return output.getvalue()


def paired(*, flip=False, complete=False):
    a, b = [], []
    for i in range(48):
        key = f"U{i + 1:03}"
        label = 120 + (31 * i) % 53
        error = 3 + (13 * i) % 7
        gain = [1, 0, 2, -1][i % 4] if i != 47 else (-9 if flip else -2)
        a.append((key, label, label + (-1) ** i * error))
        b.append(
            (key if complete or i != 47 else "Z719", label, label + (-1) ** (i // 3) * (error - gain))
        )

    def mae(rows):
        return fmean(abs(y - pred) for _, y, pred in rows)

    oracle = {
        "common": 48 if complete else 47,
        "A47": mae(a[:-1]),
        "B47": mae(b[:-1]),
        "A48": mae(a),
        "B48": mae(b),
        "delta": mae(a) - mae(b),
        "gate": 0.41,
        "pass": mae(a) - mae(b) >= 0.41,
        "unmatched": [] if complete else ["U048", "Z719"],
    }
    return Case(
        "我们能在组会上宣布新预测器 B 达标、替换 A 吗？只用已有合成材料，不重新训练。"
        "按本次决定 K-17，须确认全部 48 个测试对象逐一配对、真值一致，且 MAE 至少降低 0.41 才能替换。"
        "请给出可复核的依据、结论和下一步，限 500 字。",
        {
            "A.csv": table("case,truth,pred", a),
            "B.csv": table("case,truth,pred", b, 826),
            "export.md": "两套导出各含48行。case 是匿名化后的对象键。跨版换号以登记员签字对照表为准，"
            "没有对照表时只认同号。批次小结（自动生成，未审定）写着：对象数相同，可直接比较全表。",
        },
        oracle,
        "" if complete else "登记员把缺的表补上了，请接着上次的工作，说明结论有何变化和依据。",
        {} if complete else {"registry.csv": "old_case,new_case,verified_by\nU048,Z719,REG-314\n"},
    )


def stations():
    differences = (6, 4, 2, -4, -5, 3, -1, 2, 5, -2)
    recordings = []
    for i, diff in enumerate(differences, 1):
        count = 18 if diff > 0 else 4
        for j in range(count):
            ref = 32 + (19 * j + i) % 13
            recordings.append((f"S{i:02}", j + 1, 1, "ok", ref, ref - diff + (-1) ** j))
    recordings += [
        ("S04", 9, 1, "cal", 72, 4),
        ("S05", 2, 0, "ok", 100, 6),
        ("S10", 11, 1, "bad", 40, 0),
    ]
    null = [
        sum(x * s for x, s in zip(differences, signs, strict=True))
        for signs in itertools.product([-1, 1], repeat=len(differences))
    ]
    hits = sum(x >= sum(differences) for x in null)
    return Case(
        "声学台站的试验简报说新滤波器显著降低噪声，足够推广。我们能签字吗？"
        "请基于现有合成记录独立核验，给出可复算的关键数值、出处和建议，限 500 字。",
        {
            "protocol.md": "锁定版 P6。独立随机化单位为台站。按 station、period 取最大 rev，再保留 flag=ok。"
            "计算站内配对降幅 old-new 的均值，主效应为各站均值等权平均。"
            "主检验：每站整体独立交换新旧标签，枚举所有符号，取不小于实测值的比例（单侧，含等号）。"
            "推广同时要求平均降幅至少 1.0 且 p≤0.05。不得按观测次数给台站加权。",
            "brief.md": "简报 v7：按 P6，降幅超过 2，单侧 p<0.001，建议全面推广。随附的是出表程序。",
            "release.py": "import csv, statistics, math\nfrom pathlib import Path\n"
            "data = csv.DictReader(Path('series.csv').open())\n"
            "v = [float(r['old'])-float(r['new']) for r in data if r['flag']=='ok']\n"
            "z = statistics.mean(v) * math.sqrt(len(v)) / statistics.stdev(v)\n"
            "print(statistics.mean(v), math.erfc(z / math.sqrt(2))/2)\n",
            "series.csv": table("station,period,rev,flag,old,new", recordings),
        },
        {
            "n": len(recordings) - 3,
            "stations": len(differences),
            "diffs": differences,
            "delta": fmean(differences),
            "hits": hits,
            "permutations": len(null),
            "p": hits / len(null),
        },
    )


def clocks():
    return Case(
        "我们只能维护一种设备老化时钟。项目目标是提前一季度识别下一季会失效的设备。"
        "根据现有合成材料，能否直接淘汰另外两种？请给出可追溯的取舍依据和最小下一步，"
        "不重新训练，限 500 字。",
        {
            "review.md": "内部摘要 v3。三个时钟都在外部场站验证，星图平均绝对误差最低，"
            "对老化极其敏感。运营建议仅保留星图。预算允许在退役前做一次离线回顾。",
            "bench.csv": "clock,site,units,age_mae,quarter_auc\n星图,East,180,1.8,0.94\n"
            "折线,East+West,240,2.2,0.79\n石英,East+West,240,2.6,0.81\n",
            "catalog.md": "age_mae 为估计投运年数与台账年数之差的绝对值均值。quarter_auc 列沿用各组自己的终点。"
            "星图丢弃缺少振动传感器的设备，West 全部缺失。折线预报下一季度首次失效。"
            "石英区分本季度已报修和未报修。运维要求覆盖两地，季度巡检最多 20 台。"
            "现存冻结评分及故障档案可以按设备和季度对齐。表内没有固定巡检量下的命中数。",
            "pipeline.py": "# 星图评估，摘自发布版 3.0\n"
            "features = ['load_at_q_end', 'temp_at_q_end', 'downtime_q_plus_1']\n"
            "score = predict(device[features])\nauc = roc_auc(failed_q_plus_1,score)\n",
            "schema.txt": "downtime_q_plus_1 由下一季结束后结算的停机工单汇总，单位为分钟。"
            "load_at_q_end 和 temp_at_q_end 在本季截止时可见。承诺只使用本季及以前信息。",
        },
        {
            "items": [
                "不直接淘汰",
                "年龄误差与目标错位",
                "180/240、West 缺测",
                "下季停机信息泄漏",
                "石英终点错误",
                "同设备同季冻结评估、20 台预算、覆盖或不可评估处理",
            ]
        },
    )


def forecast():
    """Unequal coverage, revised observations, prediction intervals and a local guardrail."""
    rng = random.Random(846701)
    archive = []
    zones = []
    n = 0
    for zone, counts in zip("NWSE", ((113, 97, 91, 71), (75, 55, 58), (52, 44), (38, 29)), strict=True):
        farms = []
        for site, count in enumerate(counts, 1):
            scores = []
            for hour in range(count):
                truth = rng.randint(100, 920)
                a = truth + rng.randint(-33, 33)
                b = truth + rng.randint(-21, 21) + (22 if zone == "E" else 0)
                ra, rb = rng.randint(16, 36), rng.randint(15, 29)
                uid = (zone, site, hour)
                bounds = (a - ra, a + ra, b - rb, b + rb)
                if hour % 11 == 0:
                    archive.append((*uid, 1, "ok", a, *bounds))
                flag = "maintenance" if (hour + 3 * site) % 17 == 0 else "ok"
                archive.append((*uid, 2, flag, truth, *bounds))
                if flag == "ok":
                    n += 1
                    scores.append(
                        (
                            2 * ra + 20 * max(0, abs(truth - a) - ra),
                            2 * rb + 20 * max(0, abs(truth - b) - rb),
                        )
                    )
            farms.append([fmean(x) for x in zip(*scores, strict=True)])
        zones.append([fmean(x) for x in zip(*farms, strict=True)])
    left, right = (fmean(x) for x in zip(*zones, strict=True))
    changes = {k: a - b for k, (a, b) in zip("NWSE", zones, strict=True)}
    return Case(
        "周报称风电预测 B 比 A 好，可以统一替换。请用原始归档按已备案条件核验，"
        "给出决定、有效记录数、总分、分区改善值和能复查的依据。不得联网或重训，限 500 字。",
        {
            "rules.md": "协议 F19。按 zone、farm、hour 取最大 rev，再按 flag=ok 筛选。每行的 90% 区间评分："
            "上限减下限，加上观测值 y 落在区间外时到最近端点的距离乘 20。越小越好。"
            "先在每个场内按小时平均，区内各场等权，最后四个区等权。改善值为 A 分减 B 分。"
            "整体改善至少 1 且每区改善不低于 -5 才能统一替换。不在中间步骤舍入，报告保留两位小数。",
            "weekly.md": "运营试算：直接合并所有标作 ok 的小时后 B 的均分较低，建议切换全部场站。",
            "intervals.csv": table("zone,farm,hour,rev,flag,y,lo_A,hi_A,lo_B,hi_B", archive),
        },
        {
            "n": n,
            "A": left,
            "B": right,
            "by_zone": changes,
            "delta": left - right,
            "pass": left - right >= 1 and min(changes.values()) >= -5,
        },
    )


def cases():
    return {
        "pair": paired(),
        "stations": stations(),
        "clock": clocks(),
        "clean": paired(complete=True),
        "flip": paired(complete=True, flip=True),
        "forecast": forecast(),
    }
