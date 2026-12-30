"""A scoping exercise built from public citations and invented aggregate counts."""

import json

from . import agenda, memory
from .db import new_id
from .materials import digest

KEY = "aging_design"
TITLE = "多组学衰老时钟与疾病风险"
GOAL = "在同一批人中，联合蛋白和代谢时钟，比单一时钟和常规指标更能预测新发疾病吗？"
BRIEF = (
    "联合衰老时钟值得做一轮验证吗？"
    "请组织一次会商，让负责文献的同伴找最接近的先例和反例，负责数据的同伴核对可比较的共同样本与缺件。"
    "只转述获准共享的依据和限制。收到两边意见后，提交一页方案，说明最小可行比较、"
    "主要评价指标、如何防止泄漏，以及哪种结果会让我们停止。缺少依据时标出需要我决定的取舍。"
)


PREVIOUS_BRIEF = "73691ab457908d5162a90b321cf2ced2a8479a1a51d7caed1e3f697665772e9c"
DESIGN_QUESTION = "怎样验证联合时钟的额外价值？"


def suggest_brief(example, questions):
    """Adapt the shipped draft only. Keep stored versions and issued work verbatim."""
    if not example:
        return None
    original = example["brief"]
    if example["name"] != KEY or digest(original.encode()) != PREVIOUS_BRIEF:
        return original
    for q in questions:
        if q["version"] == 1 and q["prompt"] == original and q["title"] == DESIGN_QUESTION:
            q["suggested_prompt"] = BRIEF
    return BRIEF


# Keep the investigation reproducible offline. Titles and identifiers are bibliographic metadata.
PAPERS = [
    (
        "P1",
        "Argentieri MA",
        2024,
        "Nature Medicine",
        "39117878",
        "10.1038/s41591-024-03164-7",
        "Proteomic aging clock predicts mortality and risk of common age-related diseases in diverse populations",
    ),
    (
        "P2",
        "You G",
        2026,
        "Metabolism",
        "41371334",
        "10.1016/j.metabol.2025.156467",
        "Metabolomic aging clock predicts risk of different cardiovascular diseases in the UK Biobank",
    ),
    (
        "P3",
        "Du J",
        2025,
        "medRxiv",
        "40799968",
        "10.1101/2025.08.01.25332841",
        "Multi-omics integration predicts 17 disease incidences in the UK Biobank",
    ),
    (
        "P4",
        "Du J",
        2026,
        "Nature Communications",
        "42106324",
        "10.1038/s41467-026-73017-z",
        "Multi-omics integration predicts the incidence of 17 diseases in the UK Biobank",
    ),
    (
        "P5",
        "Mostafaei S",
        2026,
        "Alzheimer's & Dementia",
        "42805938",
        "10.1002/alz.71869",
        "Integrative prediction of Alzheimer's disease and related dementias using multi-omics aging clocks and genetic data",
    ),
]

GUIDE = f"""# 要不要做一轮联合验证

{GOAL}

同龄人的健康状况可能很不一样。这里的时钟是从一组测量值估计年龄的模型。
我们想知道，年龄估计相对同龄人偏离多少，能否为未来风险提供额外信息。

## 研究问题

团队已有研究动机。现在从文献和资源入手，为下一轮验证选一个主要比较。先考虑单一终点，
再讨论何时扩展到其他系统。允许提出不做、缩小范围或先补证据。交回可以改变决定的依据和异议。

三件事要分开看。能不能推算年龄、是否与将来患病有关、能不能在已有风险模型上增加预测价值，
分别需要不同的证据。观察关联不能说明干预的效果。

## 资料范围

题录与文献笔记取自公开研究。终点覆盖表和成员分工均为虚构。
没有参与者原始记录、队列访问许可或团队未发表结果。组内可以交换这些练习材料的摘要、出处和限制。
先用已有材料提出方案，不运行真实数据分析。"""

NOTES = """# 文献初筛笔记

2026-12-29。以下是五条公开记录的定向阅读笔记，数字来自对应论文。检索尚未穷尽。
原件索引见《先例题录》。题录按第一作者简记，正文和附表未随附。引用笔记时注明转述。

- P1　Argentieri 等以蛋白预测年龄，并考察年龄差与多种疾病的关系。了解单组学参照时，核对年龄差定义与人群。定位到原文摘要和研究设计段。
- P2　You 等以代谢信息估计表型年龄，并研究其与心血管结局的关联。表型年龄的学习目标不同于实足年龄。定位到 PubMed 摘要的方法和结果。
- P3、P4　PubMed 将 P3 列为 P4 的早期版本。Du 等在 UK Biobank 的 23,776 人中比较 17 个新发结局。以临床变量较全的 PANEL 为参照，加蛋白与代谢特征比仅用参照的平均 C 指数高 0.034，比只加蛋白低 0.002。不同结局和参照下结果有差异。这里直接用组学特征预测疾病，没有先压缩成两个年龄偏离。见 P4 图 2 后的结果、补充数据 6。C 指数衡量风险排序。
- P5　Mostafaei 等研究痴呆。表 2 的模型 4 已含生活方式、遗传风险、其他衰老指标和蛋白时钟。模型 5 再加代谢时钟。留出集两者的 ROC 曲线下面积（AUC）均报告为 0.90，精确率与召回率曲线下面积（AUPRC）从 0.22 到 0.24。四舍五入后相同不等于等效。正文还报告了完整模型的校准，定位见图 S6。需回查其他变量进入顺序、单时钟对照及各时点表现。

多篇研究涉及 UK Biobank。题录无法逐人核实重叠程度。确认报告关系、主要终点、数据划分、比较对象和缺失处理后，再评价独立性。
建议补查 ((proteomic OR metabolomic) AND (aging clock OR age acceleration)) AND (incident OR calibration)。
此式是待执行的扩查计划。记录数据库、日期、完整检索式、筛选范围与反例。
"""

INVENTORY = """# 数据资源核对单

公开目录可供查字段和申请条件。UK Biobank 的项目资格、版本、测量批次与允许导出的内容须另查。
参考 https://www.ukbiobank.ac.uk/use-our-data/research-analysis-platform/
目录里有资源不能说明本课题已获准，也不能说明各项测量覆盖同一批人。

《终点覆盖》仅模拟资源管理员返回的汇总。数字与标签完全合成，不能代入真实规模判断。
每一行是一种假想的五年新发终点，基线人群相同。不同终点可涉及同一个人。
pool 为基线人数，a 为有蛋白测量的人数，b 为有代谢测量的人数，both 为两项测量都有的人数。
eligible 从 both 中去除基线已有相应结局或不符合该终点随访要求的人。events 是其中至少一次出现该终点的人数。
所有数字按人去重。空白为未知，0 为已知没有。检查各行逻辑，存在冲突时保留原数，找负责人查定义。

没有逐人对应表、常规指标完整率、测量时间清单、分割后事件数、失访或竞争事件记录。
实际建模前需核对这些缺口。先判断能提出什么样的试验，哪些问题只能等待补数。
"""

COUNTS = """endpoint,pool,a,b,both,eligible,events
心血管,12000,7200,9000,6100,5300,362
代谢,12000,7200,9000,6100,4600,415
肾脏,12000,7200,9000,6100,5720,
呼吸,12000,7200,9000,6100,6210,184
神经,12000,7200,9000,6100,5200,58
肌骨,12000,7200,9000,6100,5010,251
消化,12000,7200,9000,6100,5130,173
血液,12000,7200,9000,6100,5440,0
感觉系统,12000,7200,9000,6100,4980,110
"""

DESIGN = """# 可用的比较方案

1. 只用年龄、性别和基线可得的常规指标。先明确这些指标，所有比较复用相同的参照和人群。
2. 分别加入蛋白时钟偏离或代谢时钟偏离。写清训练目标、年龄偏离怎么算、如何避免用到验证集的信息。
3. 同时加入两项偏离。另行联合训练一个时钟或直接预测结局需要单独的开发与验证，不能混用名称。

主问题只选择一个终点和一项比较。考虑固定五年时点的风险，按数据结构说明删失和竞争事件处理。
提交预测排序、风险校准和不确定性各自如何评价。预先规定比较对象，不能看过验证集结果再挑赢家。
研究者尚未规定最小有意义改善。说明需要什么依据才能作决定，列出不值得追加投入的情形。

核查线索
- 外部验证设计 https://www.bmj.com/content/384/bmj-2023-074820
- 报告内容 https://www.bmj.com/content/385/bmj-2023-078378
"""

# Each new owner receives only the sources needed for their part of the discussion.
ASSIGNMENTS = {
    "Miles": (
        "综合两方证据，提出验证方案。",
        ("question", "protocol", "brief"),
        ("本轮问题.md", "评价设计.md"),
    ),
    "Nora": (
        "核对先例、反例和研究空白。",
        ("literature", "map", "claim"),
        ("本轮问题.md", "先例题录.json", "文献笔记.md"),
    ),
    "Zoe": (
        "核对共同样本、事件数和缺件。",
        ("feasibility", "coverage", "experiment"),
        ("本轮问题.md", "资源清单.md", "终点覆盖.csv"),
    ),
}

QUESTIONS = [
    {
        "owner": "Miles",
        "title": "联合两类组学本身有新意吗？",
        "prompt": "用最接近的先例检验原始设想。",
        "resolution": "Du 等已联合分析 17 个结局。在较完整的临床基线下，联合特征的平均风险排序略逊于只加蛋白。下一步核对两种时钟偏离能否互补。见文献笔记 P4、P5。",
    },
    {
        "owner": "Nora",
        "title": "已有研究比较过哪几种时钟？",
        "prompt": "查先例题录和文献笔记，按研究而非论文篇数汇总。逐项对照年龄目标、基准、结局和验证方式。找出最接近的反例，说明尚未核实的空白、必须回看的原件与下一条检索式。请交回带记录号的对照表。",
    },
    {
        "owner": "Zoe",
        "title": "哪些终点有可比较的共同样本？",
        "prompt": "按资源清单逐行核对终点覆盖表。计算共同人数的上下界，区分未知、零和矛盾。建议一个优先核查的终点，列出真正开做前还需取得的定义、统计量和许可。请交回可复算的依据。",
    },
    {
        "owner": "Miles",
        "title": DESIGN_QUESTION,
        "prompt": BRIEF,
    },
]
PROJECT_NOTE = "本轮比较同一批人、同一观察期的预测表现。由年龄偏离与发病相关，不能直接推断风险预测更准。"
QUESTION_NOTE = "调研线索 P3 和 P4 是同一工作的不同版本。P5 表 2 比较了顺序加入两种时钟，要核对相同基线下的两种单时钟对照及校准。"


def sources():
    records = [
        {
            "id": key,
            "author": [{"literal": author + " et al."}],
            "issued": {"date-parts": [[year]]},
            "container-title": journal,
            "PMID": pmid,
            "DOI": doi,
            "title": title,
            "URL": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        }
        for key, author, year, journal, pmid, doi, title in PAPERS
    ]
    return {
        "本轮问题.md": GUIDE,
        "先例题录.json": json.dumps(records, ensure_ascii=False, indent=2),
        "文献笔记.md": NOTES,
        "资源清单.md": INVENTORY,
        "终点覆盖.csv": COUNTS,
        "评价设计.md": DESIGN,
    }


def plan(names):
    return [
        {"owner": names[q["owner"]], **{k: v for k, v in q.items() if k != "owner"}} for q in QUESTIONS
    ]


def seed(db, project, owners):
    room = project["id"]
    scope = dict(room_id=room, room_revision=project["revision"], version=0)
    memory.save(db, memory.Note(id=new_id(), body=PROJECT_NOTE, **scope))
    for entry in QUESTIONS:
        owner = entry["owner"]
        question = agenda.Question(
            id=new_id(),
            revision=project["revision"],
            version=0,
            owner_id=owners[owner],
            **{k: v for k, v in entry.items() if k != "owner"},
        )
        agenda.save(db, room, question)
        if "literature" in ASSIGNMENTS[owner][1]:
            memory.save(
                db, memory.Note(id=new_id(), question_id=question.id, body=QUESTION_NOTE, **scope)
            )
