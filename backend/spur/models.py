from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .materials import OUTPUT_FORMATS, safe_name

Id = Annotated[str, StringConstraints(pattern="^[a-f0-9]{32}$")]
Runtime = Literal["codex", "agy"]
ModelId = Annotated[
    str, StringConstraints(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9:._/-]*$")
]
Color = Literal["jade", "gold", "sky", "indigo", "rose", "plum", "clay", "leaf"]
Positive = Annotated[int, Field(ge=1, le=2147483647)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Work(Input):
    terminal: Literal["off", "read", "write"] = "off"
    environment: Literal["standard", "python"] = "standard"
    skills: list[Id] = Field(default_factory=list, max_length=24)
    tools: list[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,48}$")]] = Field(
        default_factory=list, max_length=16
    )

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if len(set(self.tools)) != len(self.tools) or len(set(self.skills)) != len(self.skills):
            raise ValueError("技能或工具重复。")
        if "run_python" in self.tools and (
            self.environment != "python" or "write_output" not in self.tools
        ):
            raise ValueError("运行实验需要 Python 环境和保存脚本权限。")
        if self.environment == "python" and self.terminal != "write" and "run_python" not in self.tools:
            raise ValueError("请选择 Python 实验工具或可写终端。")
        if "replay_python" in self.tools and "read_artifact" not in self.tools:
            raise ValueError("重新运行送审脚本前，请先开启“读取已提交的文件”。")
        if self.terminal == "read" and {"write_output", "replay_python"}.intersection(self.tools):
            raise ValueError("只读工作区不能写文件。")
        self.tools.sort()
        self.skills.sort()
        return self


class Skill(Input):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")
    description: str = Field(min_length=1, max_length=1024, pattern=r"^[^\x00-\x1f\x7f]+$")
    body: str = Field(min_length=1, max_length=24000, pattern=r"^[^\x00]+$")
    previous: Id | None = None


class Engine(Input):
    runtime: Runtime
    model: ModelId


class TurnEngine(Engine):
    effort: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,32}$")


class Member(Work):
    bio: str = Field(default="", max_length=400, pattern=r"^[^\x00]*$")
    name: str = Field(min_length=1, max_length=32, pattern=r"^[^\x00-\x1f\x7f]+$")
    role: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
    instructions: str = Field(default="", max_length=8000, pattern=r"^[^\x00]*$")
    runtime: Runtime
    model: ModelId
    color: Color = "jade"

    @model_validator(mode="after")
    def supported(self) -> Self:
        if self.runtime == "agy" and self.terminal != "off":
            raise ValueError("Antigravity 不支持复核终端。")
        return self


class EditMember(Member):
    revision: Positive
    disabled: bool


class Chat(Input):
    member_id: Id
    title: str = Field(default="", max_length=100)


class Title(Input):
    title: str = Field(min_length=1, max_length=100)


class Revision(Input):
    revision: Positive


class VersionRef(Input):
    id: Id
    version: Positive


class Access(Revision):
    materials: list[Id] = Field(max_length=12)
    reviewed_turns: dict[Id, str] | None = None


class Message(Revision):
    id: Id
    body: str = Field(min_length=1, max_length=32000, pattern=r"^[^\x00]+$")
    quote_id: Id | None = None
    engine: TurnEngine | None = None
    native_tools: bool | None = None


class Participant(Work):
    member_id: Id
    revision: Positive
    engine: Engine | None = None
    duty: str = Field(default="", max_length=160, pattern=r"^[^\x00-\x1f\x7f]*$")
    can_ask: bool = False
    materials: list[Id] = Field(default_factory=list, max_length=12)
    library: list[Id] = Field(default_factory=list, max_length=256)

    @model_validator(mode="after")
    def compatible(self) -> Self:
        if self.engine and self.engine.runtime == "agy" and self.terminal != "off":
            raise ValueError("请关闭课题终端后再改用 Antigravity。")
        if self.library and "search_material" not in self.tools:
            raise ValueError("资料集需要授权检索材料。")
        if len(set(self.library)) != len(self.library) or set(self.library).intersection(self.materials):
            raise ValueError("资料集和随附材料不能重复选择同一版本。")
        self.library.sort()
        return self


class Room(Input):
    kind: Literal["group", "project"]
    title: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")
    goal: str = Field(default="", max_length=3000, pattern=r"^[^\x00]*$")
    lead_id: Id | None = None
    members: list[Participant] = Field(max_length=16)

    @model_validator(mode="after")
    def scopes(self) -> Self:
        ids = {p.member_id for p in self.members}
        if len(ids) != len(self.members) or any(
            len(set(p.materials)) != len(p.materials) for p in self.members
        ):
            raise ValueError("成员或授权重复")
        if self.kind == "group" and (self.lead_id or len(ids) < 2):
            raise ValueError("群聊至少需要两位成员。")
        if self.kind == "group" and any(
            p.terminal != "off" or p.environment != "standard" or p.tools or p.skills
            for p in self.members
        ):
            raise ValueError("群聊不能开放委托工作区。")
        if self.lead_id and self.lead_id not in ids:
            raise ValueError("负责人必须在课题内。")
        if not self.lead_id and any(p.can_ask for p in self.members):
            raise ValueError("请先指定负责人。")
        return self


class EditRoom(Room, Revision):
    pass


class Stage(Revision):
    stage: Literal["paused", "active", "archived"]


ReplyMode = Literal["named", "auto"]


class DiscussionMode(Revision):
    topic_id: Id | None = None
    mode: ReplyMode


class FollowUpPolicy(Revision):
    version: Positive
    enabled: bool


class StopWork(Revision):
    instruction: str = Field(default="", max_length=1000, pattern=r"^[^\x00]*$")


def valid_expected_files(names):
    return (
        isinstance(names, list)
        and len(names) <= 12
        and all(
            isinstance(name, str)
            and len(name) <= 400
            and len(name.split("/")) <= 5
            and all(safe_name(part) for part in name.split("/"))
            and Path(name).suffix.lower() in OUTPUT_FORMATS
            for name in names
        )
        and len({name.casefold() for name in names}) == len(names)
    )


class ResearchGoal(Input):
    question: str = Field(min_length=1, max_length=16000, pattern=r"^[^\x00]+$")
    criteria: str = Field(default="", max_length=3000, pattern=r"^[^\x00]*$")
    scope: str = Field(default="", max_length=3000, pattern=r"^[^\x00]*$")
    stop_when: str = Field(default="", max_length=2000, pattern=r"^[^\x00]*$")


class ContinueWork(Input):
    source_report_id: Id
    preview_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    report: bool = False
    notes: list[Id] = Field(default_factory=list, max_length=16)
    files: list[Id] = Field(default_factory=list, max_length=12)
    material_refs: list[Id] = Field(default_factory=list, max_length=12)


class ReviseGoal(Revision):
    id: Id
    goal_revision: int = Field(ge=0, le=2147483647)
    goal: ResearchGoal
    reason: str = Field(min_length=1, max_length=2000, pattern=r"^[^\x00]+$")


class Post(Revision):
    id: Id
    kind: Literal["message", "note", "brief", "assign_task", "decision", "follow_up"]
    body: str = Field(min_length=1, max_length=16000, pattern=r"^[^\x00]+$")
    recipients: list[Id] = Field(default_factory=list, max_length=16)
    discussion_mode: ReplyMode = "named"
    engines: dict[Id, TurnEngine | None] = Field(default_factory=dict, max_length=16)
    native_tools: bool | None = None
    quote_turn: Id | None = None
    quote_post: Id | None = None
    reply_to: Id | None = None
    choice: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[^\x00\r\n]+$")
    expected_files: list[str] = Field(default_factory=list, max_length=12)
    require_review: bool = False
    isolated_review: bool = False
    panel: bool = False
    supervise: bool = False
    autonomous: bool = False
    goal: ResearchGoal | None = None
    continuation: ContinueWork | None = None
    project_question: VersionRef | None = None
    topic_id: Id | None = None
    memories: list[VersionRef] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def references(self) -> Self:
        if self.panel and self.discussion_mode == "auto":
            raise ValueError("独立评议不能同时启用自主讨论。")
        if self.panel and (
            self.kind != "message"
            or self.native_tools
            or self.quote_post
            or self.quote_turn
            or self.reply_to
            or not 3 <= len(self.recipients) <= 5
        ):
            raise ValueError("独立评议需要负责人和 2 至 4 位评议人，使用新会话和共同材料。")
        if self.discussion_mode == "auto" and (
            self.kind != "message" or self.reply_to or len(self.recipients) < 2
        ):
            raise ValueError("自主讨论只适用于有至少两位参与者的群消息。")
        if self.topic_id and (self.kind not in ("message", "note", "decision") or self.reply_to):
            raise ValueError("只有讨论消息、公告和决定能指定任务讨论。")
        if self.native_tools and (self.kind not in ("message", "brief", "assign_task") or self.reply_to):
            raise ValueError("跟进已有工作时沿用原委托的权限。")
        if self.engines and (self.kind == "note" or self.engines.keys() - set(self.recipients)):
            raise ValueError("只能为本次接收人选择模型。")
        if self.autonomous:
            if self.kind != "brief" or self.reply_to or self.continuation:
                raise ValueError("自主研究只能由负责人从一个新问题发起。")
            if self.goal and self.goal.question != self.body:
                raise ValueError("请用同一个问题发起自主研究。")
            self.goal = self.goal or ResearchGoal(question=self.body)
            self.supervise = True
        if self.memories and (not self.goal or len({m.id for m in self.memories}) != len(self.memories)):
            raise ValueError("仅新委托可使用记忆，同一条只能选择一个版本。")
        if self.project_question and (
            self.kind not in ("brief", "assign_task") or self.reply_to or self.continuation
        ):
            raise ValueError("课题任务只能关联新委托。继续研究会沿用原任务。")
        if self.choice and (
            self.kind != "decision" or not self.reply_to or self.body.partition("\n")[0] != self.choice
        ):
            raise ValueError("仅可在答复请示时选择方案，第一行须为选中方案的原文。")
        if self.supervise and (self.kind != "brief" or self.reply_to):
            raise ValueError("仅负责人接到的新委托可以启用自动跟进。")
        if self.goal and (self.kind not in ("assign_task", "brief") or self.reply_to):
            raise ValueError("研究目标只能用于发起委托。")
        if self.continuation and (not self.goal or self.quote_turn or self.quote_post):
            raise ValueError("继续研究需要明确目标，不能同时附带其他引用。")
        if self.expected_files and (
            self.kind not in ("assign_task", "brief") or not valid_expected_files(self.expected_files)
        ):
            raise ValueError("请为委托填写有效的输出文件名。")
        if self.require_review and self.kind != "brief":
            raise ValueError("只有负责人自主协作可安排独立文件复核。")
        if self.isolated_review and not self.require_review:
            raise ValueError("独立会话仅用于需要复核的委托。")
        if len(set(self.recipients)) != len(self.recipients):
            raise ValueError("接收人重复")
        if sum(bool(x) for x in (self.quote_turn, self.quote_post, self.reply_to)) > 1:
            raise ValueError("一次只能引用一条消息。")
        return self
