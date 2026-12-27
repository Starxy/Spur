"""Research planning is separate from execution and formal acceptance."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from spur.research.toolbox import ToolSelection
from spur.validation import Identifier, Question

Stage = Literal["todo", "doing", "review", "done"]
Name = Annotated[str, Field(min_length=1, max_length=14, pattern=r"^[\p{L}\p{N}_-]+$")]
Title = Annotated[Question, Field(max_length=120)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Agent(Model):
    id: Identifier
    name: Name
    role: Annotated[Question, Field(max_length=32)]
    instructions: Annotated[Question, Field(max_length=700)]
    avatar: Literal["jade", "indigo", "gold", "rose", "sky", "plum", "clay", "leaf"]
    tools: ToolSelection | None = None


class Card(Model):
    id: Identifier
    title: Title
    detail: str = Field(default="", max_length=3500)
    owner: Identifier
    stage: Stage
    kind: Annotated[Question, Field(max_length=16)]
    due: date | None = None
    taskId: Identifier | None = None
    runId: Identifier | None = None
    source: Identifier | None = None
    sourceAgent: Identifier | None = None


class NewStudy(Model):
    type: Literal["create"]
    title: Title
    goal: Question


class Edit(Model):
    revision: int = Field(ge=1)


class EditGoal(Edit):
    type: Literal["goal"]
    title: Title
    goal: Question


class SaveAgent(Edit):
    type: Literal["agent"]
    agent: Agent


class SaveCard(Edit):
    type: Literal["card"]
    card: Card


class MoveCard(Edit):
    type: Literal["move"]
    id: Identifier
    stage: Stage
    before: Identifier | None = None


class Archive(Edit):
    type: Literal["archive", "restore"]
    id: Identifier


class Adopt(Edit):
    type: Literal["adopt"]
    message: Identifier
    indices: list[Annotated[int, Field(ge=0, le=3)]] = Field(min_length=1, max_length=4)


change = TypeAdapter(Annotated[
    NewStudy | EditGoal | SaveAgent | SaveCard | MoveCard | Archive | Adopt,
    Field(discriminator="type"),
])


class Message(Edit):
    id: Identifier
    modelBinding: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    text: Question
    channel: Identifier = "team"
    agents: list[Identifier] = Field(max_length=4)
    mode: Literal["chat", "plan", "note"] = "chat"
    cardId: Identifier | None = None
    taskId: Identifier | None = None
    replyTo: Identifier | None = None
    replyAgent: Identifier | None = None


class Suggestion(Model):
    title: Title
    detail: Annotated[Question, Field(max_length=500)]
    owner: Identifier


class Plan(Model):
    answer: Question
    tasks: list[Suggestion] = Field(min_length=1, max_length=4)


def new_board(title: str, goal: str) -> dict:
    roles = [
        ("lead", "知远", "课题负责人", "把研究目标拆成可以查证的问题和分工。识别依赖、待决事项和停止条件。", "jade"),
        ("papers", "拾文", "文献研究", "提炼检索问题和相反证据，区分已知来源与建议检索方向。没有原文时不编造文献。", "gold"),
        ("data", "小数", "数据核查", "逐一核对样本、版本、缺项与原始依据。明确哪些数据还没有看到。", "sky"),
        ("stats", "方差", "统计分析", "审查比较条件、评价口径、偏差和不确定性，区分描述与推断。", "indigo"),
        ("review", "棱镜", "方法评审", "从最强反例出发，找替代解释和能区分它们的最小验证。", "rose"),
    ]
    return {
        "title": title, "goal": goal,
        "agents": [Agent(id=i, name=n, role=r, instructions=p, avatar=a).model_dump()
                   for i, n, r, p, a in roles],
        "cards": [],
    }


VESSEL_GOAL = "衰老细胞为何成片出现？只能再观察一次，怎样分辨是彼此影响还是共同受损？"


def example_board() -> dict:
    board = new_board("血管切片上的衰老细胞", VESSEL_GOAL)
    items = [
        ("design", "比较近处和远处",
         "损伤程度相近时，离细胞团越近，衰老细胞的比例还会越高吗？\n\n"
         "在血管壁同一层比较同类细胞。每个视野都列出衰老细胞数和总数。"
         "如果近处总是损伤更重，就无法分清距离和损伤各自的影响。",
         "stats", "todo", "统计分析"),
        ("counter", "别把中心算进去",
         "先圈出衰老细胞团。只看圈外，近处的衰老细胞比例还比远处高吗？\n\n"
         "先定好对照位置，再查看圈外的计数。只挑聚集最明显的视野，会高估近处的差异。",
         "review", "todo", "方法评审"),
        ("criteria", "核对两组视野",
         "甲、乙两组各看近处和远处。缺一处记录，不能把那里的细胞数记成零。\n\n"
         "在“新建核查”载入合成样例。甲、乙各有两个视野，近和远指离细胞团的距离。"
         "程序只检查视野编号。位置、细胞类型和计数还要对照原图核实。",
         "data", "doing", "数据核查"),
        ("literature", "怎样认出损伤？",
         "查哪些组织变化能独立标出损伤范围，避免用衰老细胞的位置反推损伤。",
         "papers", "doing", "文献研究"),
        ("decision", "补看损伤边界吗？",
         "把损伤范围叠回原图，找一处紧挨细胞团、却在可见损伤范围外的区域。\n\n"
         "对照血管壁同一层、损伤程度相近的远处，只比较同类细胞。"
         "如果近处的衰老细胞比例仍偏高，更值得追查衰老细胞对邻居的影响。\n\n"
         "如果比例随损伤程度变化，损伤相近时远近差别消失，就更支持共同损伤。\n\n"
         "若近处总是损伤更重，就暂时分不清。固定切片看不出谁先衰老，也无法证明衰老加速。",
         "human", "review", "待决问题"),
        ("question", "记下切片上的现象",
         "我们观察血管组织切片时发现，衰老细胞往往成片聚集，很少单独出现。\n\n"
         "是衰老细胞加速了周围细胞的衰老，还是同一处损伤让这些细胞一起衰老？\n"
         "如果只能再做一次观测，什么结果最能区分这两种解释？",
         "lead", "done", "研究设计"),
    ]
    board["cards"] = _cards(items)
    return board


def legacy_board() -> dict:
    """Keep old report links and their original discussion context together."""
    board = new_board("未见供体上的模型比较", "面对训练时未见过的供体，模型 B 的预测误差还会低于 A 吗？")
    items = [
        ("design", "设计逐供体对照表", "先列出两种方法的误差与配对差，标明哪些样本缺少结果。", "stats", "todo", "统计分析"),
        ("counter", "找出可能推翻结论的反例", "如果优势只来自一位供体，怎样检验结论的稳健性？", "review", "todo", "方法评审"),
        ("criteria", "核对训练集与评价集是否重叠", "需要 D01 到 D04 的训练清单和评价范围。逐项标记未见、重叠或未知。", "data", "doing", "数据核查"),
        ("literature", "梳理跨供体验证方法", "整理留一供体验证的适用条件，对照当前实验划分。", "papers", "doing", "文献研究"),
        ("decision", "确定正式比较的纳入条件", "先确认四位供体是否都有配对结果。缺项时，是否只报告描述性结果？", "human", "review", "待决问题"),
        ("question", "明确研究问题与比较对象", "以未见供体为对象，比较模型 A 与 B 的预测误差。", "lead", "done", "研究设计"),
    ]
    board["cards"] = _cards(items)
    return board


def _cards(items):
    return [Card(id=i, title=t, detail=d, owner=o, stage=s, kind=k).model_dump()
            for i, t, d, o, s, k in items]
