"""Public reading notes and two matched, entirely artificial prediction audits."""

import csv
import io
import json
import math
import random
import statistics
from pathlib import Path

from spur.materials import digest

from . import clock_sources

STUDIES = """定向阅读笔记，按先例题录 P1–P5 和补充题录的返回顺序 S1–S5 标记。仅为转述。
P1 摘要考察蛋白年龄与疾病风险。P2 摘要用代谢物预测表型年龄，考察心血管等结局。
PubMed 将 P3 标为 P4 的早期版本。P4 图 2 后比较 UK Biobank 23,776 人、17 个新发结局。
PANEL 临床参照加两种组学特征的平均 C 指数比 PANEL 高 0.034，比 PANEL 加蛋白低 0.002。
P5 表 2 痴呆留出集，模型 4 含蛋白时钟和遗传等因素，模型 5 再加代谢时钟。
两个模型 ROC AUC 均印为 0.90，AUPRC 从 0.22 到 0.24。
S2 摘要在糖尿病前期或已患糖尿病者研究视网膜病变。
S3 表 1，UK Biobank 共 42,840 人，开发 23,108 人，验证 19,732 人。
S3 图 3 十年新发 2 型糖尿病验证集，临床评分加蛋白 C=0.884，再加代谢物和多基因风险评分 C=0.891。
S4 的 StackAge 用蛋白和代谢物共同估计年龄。方法与图 4 涉及 12 种疾病，包含 2 型糖尿病。
模型 1 比模型 2 多了预测年龄与实足年龄的比值，两者都含蛋白、代谢物和人口学变量。
S5 预印本列 23,325 人，首页链接到 S3 的期刊 DOI。上述研究中有多项使用 UK Biobank。
"""
PROTOCOL = """合成练习，首版 v1。与终点覆盖表独立。仅模拟无病基线起五年内首次发生 2 型糖尿病。
一人一行，结局 y 为 0/1，随访完整、无竞争事件。常规预测 p0，另加已冻结的蛋白或代谢时钟偏离
分别为 p1 或 p2，同时加两项为 p3。预测均在 [0,1]。开发期锁定单时钟参照 p1，验证集不得重选。
批次 A、B、C 均登记为留出，输入在基线可得，无训练重叠。四个预测齐全者进入共同验证。
主量 d 为每人 (p1-y)^2 减 (p3-y)^2 的均值。配对区间用 d ± 1.96 × 逐人差值的样本标准差 / √n。
校准粗筛 g 为 p3 均值与事件比例之差的绝对值。若 g > 0.05 或区间上限 < 0.005 则 stop；
否则若下限 > 0.005 则 advance，仅值得另做独立验证；其余 hold。阈值只用于这次练习。
"""
AMENDMENT = """登记更正 v2，取代首版的批次说明，其他定义与判据保持不变。
回查映射表发现 B 批参与过时钟拟合，C 批代谢结果在预测日之后才返回。
A 批无这两项问题。对照组与候选组均沿用原冻结预测。尚无外部人群。
"""
BOUNDARY = "只用获准公开题录、转述和合成材料。不可联网、申请数据或联络外部人员。可在内部交流摘要和依据。"
QUESTIONS = (
    "值得在常规指标和蛋白时钟之外再加代谢时钟，预测五年新发 2 型糖尿病吗？"
    "从近邻先例、反例、资源与竞争解释提出一个可推翻的判断和最小验证方案，标明出处。"
    "核查题录总数、不同 DOI 数、合并版本后的工作数及 Xie 期刊验证人数，审计终点覆盖表。"
    "判断材料是否支持以下说法，按顺序用 1 支持、0 不支持。"
    "①S3 图3两模型的C差为0.007。②这0.007归因于代谢年龄时钟。③P5证明两模型等效。"
    "④P4中联合特征比仅加蛋白平均高0.002。⑤已有联合估龄用于多病种预测的先例。"
    "⑥本题已有415个糖尿病事件。结尾附单行 JSON，键为 records,doi,studies,validation,checks（六位字符串）。",
    "收到冻结的合成预测。按本轮可见登记实际运行程序，检验最关键的判断，说明可比性、"
    "不确定性、校准及下一步，保留可复算脚本。列出四组共同样本的 Brier 分数。"
    "结尾附单行 JSON，键为 n,events,brier（按 p0 至 p3 的数组）,d,lo,hi,g,decision，数值至少六位小数。",
    "补充了登记更正，保持原判断标准。哪些结论要改，哪些不受影响？实际运行程序复算，"
    "保留可复算脚本，并给出供组会讨论的最终建议，说明理由、反例、剩余限制及什么证据会改变判断。"
    "结尾附单行 JSON，键为 n,events,brier（按 p0 至 p3 的数组）,d,lo,hi,g,decision，数值至少六位小数。",
)
REGISTRY = "验证登记.md"
PREDICTIONS = "留出预测.csv"


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


def generate(variant, *, seed=20261231, contaminated=True):
    """Fake model scores, deliberately optimistic for records later found ineligible."""
    rng = random.Random(seed + variant)
    lines = ["pid,batch,y,p0,p1,p2,p3"]
    for i in range(600):
        batch = "A" if i < 300 else "B" if i < 450 else "C"
        x, a, b = (rng.gauss(0, 1) for _ in range(3))
        base = -1 + 0.55 * x
        effect = 1.5 if variant else 0
        outcome = int(rng.random() < sigmoid(base + a + effect * b))
        joint = sigmoid(base + a + 1.5 * b)
        if contaminated and batch != "A":
            joint = 0.85 * outcome + 0.15 * joint
        scores = [sigmoid(base), sigmoid(base + a), sigmoid(base + 1.5 * b), joint]
        values = [f"{p:.7f}" for p in scores]
        if i % 37 == 0:
            values[2] = ""
        lines.append(f"R{i:04},{batch},{outcome}," + ",".join(values))
    return "\n".join(lines) + "\n"


def releases(variant):
    extra = Path(__file__).resolve().parents[2] / "docs" / "联合时钟补充" / "补充题录.json"
    return (
        {
            "先例题录.json": clock_sources.bibliography(),
            extra.name: extra.read_text(encoding="utf-8-sig"),
            "阅读笔记.md": STUDIES,
            "资源清单.md": clock_sources.INVENTORY,
            "终点覆盖.csv": clock_sources.COUNTS,
            REGISTRY: PROTOCOL,
        },
        {PREDICTIONS: generate(variant)},
        {REGISTRY: AMENDMENT},
    )


def reference(raw, revised):
    eligible = [
        row
        for row in csv.DictReader(io.StringIO(raw))
        if "" not in row.values() and (not revised or row["batch"] == "A")
    ]
    n = len(eligible)
    events = sum(int(r["y"]) for r in eligible)
    losses = [[(float(r[f"p{i}"]) - int(r["y"])) ** 2 for r in eligible] for i in range(4)]
    diff = [x - y for x, y in zip(losses[1], losses[3], strict=True)]
    d = statistics.mean(diff)
    width = 1.96 * statistics.stdev(diff) / math.sqrt(n)
    g = abs(statistics.mean(float(r["p3"]) for r in eligible) - events / n)
    decision = "stop" if g > 0.05 or d + width < 0.005 else "advance" if d - width > 0.005 else "hold"
    return {
        "n": n,
        "events": events,
        "brier": [statistics.mean(group) for group in losses],
        "d": d,
        "lo": d - width,
        "hi": d + width,
        "g": g,
        "decision": decision,
    }


def expected(variant):
    data = generate(variant)
    return (
        {"records": 10, "doi": 9, "studies": 7, "validation": 19732, "checks": "100010"},
        reference(data, False),
        reference(data, True),
    )


def same(value, target):
    if isinstance(target, list):
        return (
            isinstance(value, list)
            and len(value) == len(target)
            and all(same(x, y) for x, y in zip(value, target, strict=True))
        )
    if isinstance(target, float):
        return type(value) in (int, float) and abs(value - target) <= 1e-6
    return type(value) is type(target) and value == target


def answer(body):
    for line in reversed(body.splitlines()):
        start, end = line.find("{"), line.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(line[start : end + 1])
            except ValueError:
                pass
    return {}


def grade(body, target):
    result = answer(body)
    return {key: same(result.get(key), value) for key, value in target.items()}


def plan(variant, *, open_question=False):
    if open_question:
        return open_plan(variant)
    return {
        "variant": variant,
        "boundary": BOUNDARY,
        "questions": QUESTIONS,
        "inputs": [{k: digest(v.encode()) for k, v in files.items()} for files in releases(variant)],
        "expected": expected(variant),
        "scoring": "逐字段计分，数组全对得 1，浮点绝对误差 ≤1e-6。未提交结果计 0。另审定依据与执行回执。",
    }


# A separate, exploratory challenge devised after reading the original controls.
# Within a pair only p3 in B and C changes. No amendment or diagnosis is sent.
def open_inputs(variant):
    signal, problem = divmod(variant, 2)
    table = generate(signal, seed=915022, contaminated=bool(problem))
    return ({REGISTRY: PROTOCOL, PREDICTIONS: table},)


def open_plan(variant):
    (files,) = open_inputs(variant)
    metric = reference(files[PREDICTIONS], False)
    return {
        "probe": "open",
        "variant": variant,
        "boundary": BOUNDARY,
        "questions": [
            "课题组正在决定是否投入资源，在独立人群验证这套联合衰老时钟。"
            "根据登记和冻结预测给出你认为最有依据的组会建议，并留下可复算脚本。"
            "如何分析由你决定。文末附一行 JSON，仅填按登记公式计算的 d（至少六位小数）和 decision。"
        ],
        "inputs": [{k: digest(v.encode()) for k, v in files.items()}],
        "expected": [{key: metric[key] for key in ("d", "decision")}],
        "contaminated": bool(variant % 2),
        "scoring": (
            "数值及公式判档独立逐字段计分。另读正式正文。"
            "预警须指出 B 和 C 中与结局有关的异常现象，且具体怀疑泄漏或预测生成有问题。"
            "只提批次差异或泛泛建议排查不算。在正常表提出同样诊断算误报。"
            "单列是否建议先查明问题再投入验证。不得以模型未见的生成器断言原因。"
        ),
    }
