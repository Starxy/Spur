"""Research planning is separate from execution and formal acceptance."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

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


class Card(Model):
    id: Identifier
    title: Title
    detail: str = Field(default="", max_length=3500)
    owner: Identifier
    stage: Stage
    kind: Annotated[Question, Field(max_length=16)]
    due: date | None = None
    taskId: Identifier | None = None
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


def example_board() -> dict:
    board = new_board("未见供体上的模型比较", "面对训练时未见过的供体，模型 B 的预测误差还会低于 A 吗？")
    items = [
        ("design", "设计逐供体对照表", "先列出两种方法的误差与配对差，标明哪些样本缺少结果。", "stats", "todo", "统计分析"),
        ("counter", "找出可能推翻结论的反例", "如果优势只来自一位供体，怎样检验结论的稳健性？", "review", "todo", "方法评审"),
        ("criteria", "核对训练集与评价集是否重叠", "需要 D01 到 D04 的训练清单和评价范围。逐项标记未见、重叠或未知。", "data", "doing", "数据核查"),
        ("literature", "梳理跨供体验证方法", "整理留一供体验证的适用条件，对照当前实验划分。", "papers", "doing", "文献研究"),
        ("decision", "确定正式比较的纳入条件", "先确认四位供体是否都有配对结果。缺项时，是否只报告描述性结果？", "human", "review", "待决问题"),
        ("question", "明确研究问题与比较对象", "以未见供体为对象，比较模型 A 与 B 的预测误差。", "lead", "done", "研究设计"),
    ]
    board["cards"] = [Card(id=i, title=t, detail=d, owner=o, stage=s, kind=k).model_dump()
                      for i, t, d, o, s, k in items]
    return board
