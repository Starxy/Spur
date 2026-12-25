"""候选由已验收的证据触发。这里没有案例名、预置结论或外部模型调用。"""

from dataclasses import dataclass
from math import isfinite

from challenges import applicable


@dataclass(frozen=True)
class Probe:
    title: str
    role: str
    focus: str
    scope: str
    cost: int
    priority: tuple  # 会改变决定、区分解释、可解锁的工作（均为演示策略的序位）
    challenge: str
    before: str
    branches: tuple


OPS = {
    "prior": Probe(
        "检查已有工作",
        "文献研究员",
        "N",
        "reading",
        0,
        (3, 3, 3),
        "如果已有工作也做过相关预测，原创性还能落在哪里？",
        "先核对任务、比较对象和来源范围，避免把宽泛的首次预测当贡献。",
        ("找到先例就缩小新意表述", "没有找到时保留未核实", "只有相邻工作就标明任务差异"),
    ),
    "review_scope": Probe(
        "检查比较条件",
        "数据核查员",
        "P",
        "audit",
        0,
        (3, 2, 3),
        "同一对象重复出现，或比较规则在看结果后修改，都可能产生虚假的优势。",
        "先核对可辨认的对象、行键、排除清单、主要指标和冻结声明。",
        ("条件齐备才进入配对比较", "发现交叉就隔离该批", "缺字段只请求缺项"),
    ),
    "compare": Probe(
        "更换比较基线",
        "统计分析员",
        "P",
        "compute",
        2,
        (3, 3, 3),
        "如果只赢了弱对照，复杂方法本身的增益还成立吗？",
        "在同一批记录上同时算弱对照、简单对照与候选方法。只按预先指定的简单对照决定是否扩展。",
        (
            "达到预设差值就查来源和结构贡献",
            "落后则停止自动扩大",
            "正差不足时保留数值，不把它写成达标",
        ),
    ),
    "slices": Probe(
        "拆开来源看差异",
        "异质性核查员",
        "P",
        "compute",
        1,
        (3, 3, 2),
        "总体改善会不会只来自占比较大的来源？",
        "按预先列出的来源查看配对误差和方向。分组结论仅作诊断。",
        ("方向一致时保留总体限定", "方向相反时提出构成解释", "只有一个来源时限制外推"),
    ),
    "control": Probe(
        "核对结构的独立贡献",
        "方法研究员",
        "S",
        "compute",
        2,
        (3, 3, 2),
        "额外输入或模型容量也可能解释收益。换掉独特结构后，优势还剩多少？",
        "使用同信息、同容量的结构对照。对照声明缺失时不得归因。",
        ("达到差值只记工程增益", "未达标则收回结构归因", "对照不可比时等待合格材料"),
    ),
    "external": Probe(
        "开启保留批次复核",
        "外部复核员",
        "X",
        "transfer",
        3,
        (3, 3, 1),
        "换到未参与选择的一批对象，原判断会不会反过来？",
        "仅在核对资格声明、排除对象重叠且获准后读取保留批次。不能按其结果重新选模型再报首次验证。",
        ("达到门槛仍须限定批次", "未达标则限制迁移主张", "材料未到或对象重叠时隔离"),
    ),
    "mix": Probe(
        "核算来源构成解释",
        "统计复核员",
        "M",
        "compute",
        1,
        (3, 3, 1),
        "如果只改变来源比例，能否重现外批差值？来源内部也可能发生变化。",
        "保持首批各来源差值不变，只换成外批的份额，再比较预期与实际差值。",
        ("差额在容差内只记与解释相容", "剩余差异大则需要其他解释", "新来源缺乏参照就标记不可估"),
    ),
    "contrast": Probe(
        "比较反方补查方案",
        "差异分析员",
        "D",
        "compute",
        1,
        (3, 3, 1),
        "如果构成解释不足，是否只有某个来源的表现发生下降？",
        "从已批准的来源集合生成若干候选，对照不同解释下的预期回答，选择能排除最多解释的一项。",
        (
            "定位一个来源只生成待查问题",
            "多个来源下降时保留共同和分别变化两种可能",
            "解释集不全时重新提案",
        ),
    ),
    "probe_new": Probe(
        "检验反方新增的问题",
        "差异核查员",
        "Q1",
        "compute",
        1,
        (3, 3, 1),
        "两个来源可能一升一降。仅核对总差会漏掉什么？",
        "按已登记提案比较来源内的差值变化。只按冻结的容差判断方向。",
        (
            "全在容差内，保留稳定描述",
            "存在变化，撤回组内稳定推断",
            "没有匹配情形，退回重新设计解释",
        ),
    ),
    "expand": Probe(
        "扩大投入",
        "课题负责人",
        "X",
        "approval",
        0,
        (3, 1, 0),
        "现有结果是否值得新增资源？",
        "必须按具体目的、范围与投入上限另行批准。",
        ("批准后开新委托", "否决则保留原证据", "不明确就继续等待"),
    ),
    "causal": Probe(
        "审查机制解释",
        "因果审查员",
        "C",
        "identification",
        0,
        (3, 3, 0),
        "即使预测成立，哪些竞争解释仍没被排除？",
        "本例只提供预测误差，缺少区分机制的证据。",
        ("独立材料另开审查", "出现致命反例则重审", "当前材料不作因果裁决"),
    ),
}
SCIENTIFIC = tuple(k for k in OPS if k not in ("expand", "causal"))
ACTORS = {
    "prior": ("文献反方", "资料复核员"),
    "review_scope": ("方法反方", "清单复核员"),
    "compare": ("基线审查员", "配对复核员"),
    "slices": ("迁移反方", "分层复核员"),
    "control": ("归因反方", "等条件复核员"),
    "external": ("泛化反方", "外批复算员"),
    "mix": ("解释审查员", "加权复算员"),
    "contrast": ("归因审查员", "差异复算员"),
    "probe_new": ("解释反方", "方向复算员"),
}
INIT = {
    "N": ("新意", "系统提出的宽泛首创说法能否保留？", "需核查", "独特贡献尚未确定。"),
    "P": (
        "预测增益",
        "批 X 中，候选相对指定简单基线的误差是否下降到约定程度？",
        "未检验",
        "需在一致条件下比较。",
    ),
    "S": (
        "结构贡献",
        "同信息和同容量下，显式结构是否还有增益？",
        "未检验",
        "仅对普通基线领先不足以归因。",
    ),
    "X": (
        "跨批复现",
        "固定比较在未参与选择的批 Y 上是否仍达到门槛？",
        "未检验",
        "需要合格的新材料。",
    ),
    "C": (
        "机制解释",
        "现有证据能否区分所提机制与其他产生相同观察的解释？",
        "不可判定",
        "只有误差记录，无法识别机制，也没有检验反事实预测。",
    ),
}


def validate_policy(p):
    def integer(k, lower, upper):
        if type(p.get(k)) is not int or not lower <= p[k] <= upper:
            raise ValueError("策略整数字段无效 " + k)

    integer("min_rounds", 3, 100)
    integer("max_rounds", p["min_rounds"], 100)
    integer("budget", 0, 100000)
    for k in ("allowed", "paused"):
        if type(p.get(k)) is not list or any(
            x not in ("reading", "compute", "transfer", "audit") for x in p[k]
        ):
            raise ValueError("授权范围不明 " + k)
    if p.get("metric") != "MAE":
        raise ValueError("本例仅登记 MAE")
    if type(p.get("allow_sample_diagnosis")) is not bool:
        raise ValueError("缺诊断范围声明")
    for name in ("threshold", "tolerance"):
        v = p.get(name)
        if (
            type(v) not in (int, float)
            or not isfinite(v)
            or not 0 <= v <= 100000
            or round(v, 4) != v
        ):
            raise ValueError("无效比较参数 " + name)
    if p["threshold"] <= 0:
        raise ValueError("门槛须为正")
    return p


def initial(policy):
    return {
        "h": {
            k: {
                "label": v[0],
                "claim": v[1],
                "status": v[2],
                "reason": v[3],
                "version": 1,
                "basis": [],
                "revises": None,
            }
            for k, v in INIT.items()
        },
        "done": {},
        "blocked": {},
        "spent": 0,
        "count": 0,
        "paused": policy["paused"][:],
        "stopped": False,
        "pi": [],
        "questions": [],
        "flags": {},
        "review_freeze": False,
    }


def put(s, key, status, reason, ev, claim=None, label=None):
    old = s["h"].get(key)
    if old is None and (not claim or not label):
        raise ValueError("新假设需要主张与名称")
    v = old["version"] + 1 if old else 1
    s["h"][key] = {
        "label": label or old["label"],
        "claim": claim or old["claim"],
        "status": status,
        "reason": reason,
        "version": v,
        "basis": (old["basis"] if old else []) + [ev],
        "revises": (f"{key}.{v - 1}" if old else None),
    }


def meaningful_actions(s):
    """按证据提出候选。并非在开始就生成七个任务。"""
    d = s["done"]
    f = s["flags"]
    hist = s["blocked"]
    out = {}

    def add(k, why):
        if k not in d:
            out[k] = why

    add("prior", "先确定声称的创新是否已有先例。")
    add("review_scope", "核实合成比较条件。此项与文献核查可以并行。")
    if {"prior", "review_scope"} <= set(d):
        add("compare", "核实基本前提后，用有竞争力的对照检验主张 P。")
    if f.get("pass_local"):
        add("slices", "首批达到门槛。优先排除总体平均掩盖的方向差异。")
        add("control", "完整模型领先仍不能将增益归于显式结构。")
        if "slices" in d and ("control" in d or "control" in hist):
            add("external", "判断能否跨批保持。缺结构对照只限制结构归因，仍可核查整体预测。")
        add("expand", "列为导师选项。没有自动投入权限。")
    if "external" in d and (f.get("opposite") or not f.get("pass_external")):
        add("mix", "常规比较无法解释批间差异，新增一个只读的构成核查。")
    if applicable(s):
        add("contrast", "构成解释不足。让不同补查方案竞争一次只读诊断机会。")
    if "inquiry" in s:
        add("probe_new", "已收到未列入原计划的可核验反例。需区分总体吻合与来源内稳定。")
    add("causal", "预测不能替代机制识别，保留待审事项。")
    return out


def shortlist(s, p):
    """先做硬约束检查，通过后按序位向量比较，再按低成本和固定编号破同分。"""
    items = []
    for k, why in meaningful_actions(s).items():
        x = OPS[k]
        block = ""
        if s["stopped"]:
            block = "导师已停止这份委托"
        elif s["review_freeze"]:
            block = "复算发生冲突，等独立复审"
        elif k == "expand":
            block = "须导师明确批准，不能自动扩大"
        elif k == "causal":
            block = "缺少可区分机制的独立证据"
        elif k in s["blocked"]:
            block = s["blocked"][k]["why"]
        elif s["count"] >= p["max_rounds"]:
            block = "到达轮次上限"
        elif x.scope in s["paused"]:
            block = "该类任务已暂停"
        elif x.scope not in p["allowed"]:
            block = "本次未授权"
        elif x.cost + s["spent"] > p["budget"]:
            block = "余量不足"
        elif k in ("mix", "contrast", "probe_new") and (
            "transfer" in s["paused"] or "transfer" not in p["allowed"]
        ):
            block = "外批核查已暂停或未授权"
        elif k in ("mix", "contrast", "probe_new") and not p["allow_sample_diagnosis"]:
            block = "未授权新增诊断"
        estimates = {
            "prior": 1,
            "review_scope": 1,
            "compare": 2,
            "slices": 1,
            "control": 2,
            "external": 3,
            "mix": 1,
            "contrast": 1,
            "probe_new": 1,
        }
        items.append(
            {
                "estimated": estimates.get(k),
                "id": k,
                "title": x.title,
                "role": x.role,
                "focus": x.focus,
                "scope": x.scope,
                "cost": x.cost,
                "rank": list(x.priority),
                "why": why,
                "blocked": block,
                "expected": list(x.branches),
                "challenge": x.challenge,
            }
        )
    items.sort(
        key=lambda a: (
            bool(a["blocked"]),
            *[-n for n in a["rank"]],
            a["cost"],
            a["estimated"] or 999,
            a["id"],
        )
    )
    for i, t in enumerate(items):
        if t["blocked"]:
            t["rank_reason"] = t["blocked"]
        elif i == 0:
            t["rank_reason"] = "条件齐备，在本次可执行动作中优先。"
        else:
            top = items[0]
            if t["rank"] != top["rank"]:
                t["rank_reason"] = "可执行，影响、区分力或解锁范围的序位较低。"
            elif t["cost"] != top["cost"]:
                t["rank_reason"] = "同等优先时先做成本更低的检查。"
            elif t["estimated"] != top["estimated"]:
                t["rank_reason"] = "同等成本下优先较短的动作。"
            else:
                t["rank_reason"] = "同分，按稳定编号确定次序。"
    return items
