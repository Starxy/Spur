"""Synthetic evidence fixture used only by tests."""

import csv
import io
import json

KEY = "test_reading"
TITLE = "文献选句核对"
GOAL = "用 12 篇合成短文，比较两种每篇只选五句的读法。决定哪些断言必须回到原文核实。"
BRIEF = "请核对每篇只选五句是否足够。比较两张选句表，给出需要回查原文的条件。"
ASSIGNMENTS = {
    "Miles": (
        "汇总两种读法的取舍，给出回查条件。",
        ("design", "reporting", "revision"),
        ("选句约定.md",),
    ),
    "Nora": (
        "核对判据、原文、反例和限制条件，区分题录与实际证据。",
        ("synthesis", "design"),
        ("选句约定.md", "逐句原文.md", "合成题录.json", "标注判据.csv", "邻近五句.csv", "回引五句.csv"),
    ),
    "Zoe": (
        "独立复算两份选句表的逐篇变化与复测覆盖，保留计算结果。",
        ("analysis", "synthesis"),
        ("选句约定.md", "标注判据.csv", "邻近五句.csv", "回引五句.csv"),
    ),
}
GUIDE = """# 固定五句复核

本练习改编自组内的论文出处复核问题。文献、句子、选句和数字全部合成。
我们把论文中的条件和效果换成仪器、软件与测量，保留远距离定义、限定语和独立复测的难点。
这些结果不代表原课题的结果，也不能用于估计真实论文上的表现。

## 要核对什么

是否用引入首读引文的五句摘录替代人工回看原文？比较“邻近”和“回引”。
两种都只能看同篇的五个不同句号编号，顺序不计，不能借用另一种方法读过的句子。
题录用于找原件，核查以《逐句原文》为准。选句表已冻结，不能事后补成六句。

## 判据

1. 以 paper_id 配对，不能按行号配对。所有篇都进入局部判定的分母。
   五句同时覆盖标注表中的 definition（对象）、observation（结果）、boundary（限制），局部才通过。
2. 只有 confirmation 非空的篇目原文才有独立复测。以这些篇为固定分母，
   局部通过且五句中还有对应 confirmation 才能声称核实操作成效。空格不计失败或成功。
3. 分别列出回引相对邻近的新增、丢失、共同通过、共同未过的篇号，保留原句编号。
   不用平均分抵消具体退步。若一篇局部退步或任一可复测篇的成效没有核实，
   不能靠五句停止查证。即使全部通过，也只支持扩大验证。

对照表是本练习冻结的人工判据。先按表复算，再核对原文。若质疑标注，另列理由与影响。
"""

# title, operational definition, observed result, boundary, optional independent check
ARTICLES = [
    ("双钟校时", "蓝线表示双钟联合校时。", "蓝线的日均漂移减半。", "夜间未布点。", ""),
    (
        "窄带滤波",
        "N 档把通带缩到原来一半。",
        "N 档的噪声低了两格。",
        "只测了室温。",
        "独立频谱仪确认实际通带已减半。",
    ),
    ("窗口缓存", "C2 指两页缓存。", "C2 的中位耗时下降。", "尾部耗时没有改善。", ""),
    (
        "桥面监测",
        "橙线对应重新校零的应变计。",
        "橙线的波动小于灰线。",
        "两线所在桥段的载荷不同，不能归因于校零。",
        "",
    ),
    (
        "光谱拼接",
        "M 指双区重叠拼接。",
        "M 的接缝残差下降。",
        "只比较了第一批样片。",
        "盲测图卡证实两区确有重叠。",
    ),
    ("雨量订正", "试组使用迎风校正。", "试组的季偏差变小。", "山口站没有下降。", ""),
    ("迟到包重排", "R 组启用接收端重排。", "R 组丢包更少。", "高负载试次未完成。", ""),
    (
        "镜筒隔热",
        "T 组安装泡棉隔层。",
        "T 组的焦点漂移较小。",
        "没有覆盖长曝光。",
        "另置温度计证实镜筒温差已缩小。",
    ),
    ("稀疏重建", "方案 Q 表示仅用奇数帧作输入。", "Q 的平均误差降低。", "包含运动的帧反而变差。", ""),
    ("航线插值", "K 列使用分段插值。", "K 列的中位偏差更小。", "独立航次没有复现这一下降。", ""),
    (
        "振动台支架",
        "B 台增加了减振垫。",
        "B 台读数总体更稳。",
        "两台的负载没有配平。",
        "加速度计复测确认支架振幅下降。",
    ),
    ("压缩编码", "L 是无损编码。", "L 的存档更小。", "纯噪声样本被排除。", ""),
]

# Sentence roles vary by paper. Filler is intentionally plausible but not evidence.
SLOTS = [
    (1, 4, 5, 0),
    (2, 5, 6, 7),
    (2, 4, 7, 0),
    (2, 4, 8, 0),
    (1, 5, 6, 8),
    (3, 4, 7, 0),
    (2, 6, 7, 0),
    (3, 4, 5, 8),
    (1, 6, 7, 0),
    (3, 5, 8, 0),
    (1, 5, 7, 8),
    (3, 4, 6, 0),
]
NEAR = (
    "13456",
    "24567",
    "23457",
    "23458",
    "14568",
    "23457",
    "24567",
    "23456",
    "34567",
    "34567",
    "12458",
    "23456",
)
CITED = (
    "12457",
    "12567",
    "12467",
    "23456",
    "13456",
    "13467",
    "23567",
    "13458",
    "14567",
    "13568",
    "13568",
    "13468",
)


def table(columns, rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns.split())
    writer.writerows(rows)
    return stream.getvalue()


def sources():
    originals, index, criteria = ["# 逐句原文 · 合成短文，编号仅在篇内有效"], [], []
    for i, ((title, *claims), slots) in enumerate(zip(ARTICLES, SLOTS, strict=True), 1):
        key = f"P{i:02}"
        sentences = [
            "附录列出设备编号。",
            "试验在同一周完成。",
            "记录时间按秒对齐。",
            "图中展示首轮结果。",
            "误差条给出组内范围。",
            "原始曲线附后。",
            "采集程序未升级。",
            "后续工作将扩大样本。",
        ]
        for number, claim in zip(slots, claims, strict=True):
            if number:
                sentences[number - 1] = claim
        originals.append(f"\n## {key} {title}")
        originals.extend(f"S{j} {line}" for j, line in enumerate(sentences, 1))
        index.append({"id": key, "title": f"{key} {title}（合成）", "abstract": claims[1]})
        criteria.append([key, *(f"S{n}" if n else "" for n in slots)])

    def selections(picks, reverse):
        rows = [[f"P{i:02}", *(f"S{n}" for n in nums)] for i, nums in enumerate(picks, 1)]
        return table("paper_id s1 s2 s3 s4 s5", rows[::-1] if reverse else rows)

    return {
        "选句约定.md": GUIDE,
        "合成题录.json": json.dumps(index, indent=2, ensure_ascii=False) + "\n",
        "逐句原文.md": "\n".join(originals) + "\n",
        "标注判据.csv": table("paper_id definition observation boundary confirmation", criteria),
        "邻近五句.csv": selections(NEAR, False),
        "回引五句.csv": selections(CITED, True),
    }
