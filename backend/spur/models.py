from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, StringConstraints(pattern="^[a-f0-9]{32}$")]
Runtime = Literal["codex", "agy"]
Color = Literal["jade", "gold", "sky", "indigo", "rose", "plum", "clay", "leaf"]
Positive = Annotated[int, Field(ge=1, le=2147483647)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Member(Input):
    name: str = Field(min_length=1, max_length=32, pattern=r"^[^\x00-\x1f\x7f]+$")
    role: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
    instructions: str = Field(default="", max_length=8000, pattern=r"^[^\x00]*$")
    runtime: Runtime
    model: str = Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9:._/-]*$")
    terminal: Literal["off", "read", "write"] = "off"
    color: Color = "jade"

    @model_validator(mode="after")
    def supported(self) -> Self:
        if self.runtime == "agy" and self.terminal != "off":
            raise ValueError("Antigravity 当前仅开放材料工具。")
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


class Access(Revision):
    materials: list[Id] = Field(max_length=12)


class Message(Revision):
    id: Id
    body: str = Field(min_length=1, max_length=32000, pattern=r"^[^\x00]+$")
    quote_id: Id | None = None


class Participant(Input):
    member_id: Id
    revision: Positive
    duty: str = Field(default="", max_length=160, pattern=r"^[^\x00-\x1f\x7f]*$")
    can_ask: bool = False
    materials: list[Id] = Field(default_factory=list, max_length=12)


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
            raise ValueError("临时群聊至少需要两位成员。")
        if self.kind == "project" and not self.goal:
            raise ValueError("请填写课题目标。")
        if self.lead_id and self.lead_id not in ids:
            raise ValueError("负责人必须在课题内。")
        if not self.lead_id and any(p.can_ask for p in self.members):
            raise ValueError("请先指定负责人。")
        return self


class EditRoom(Room, Revision):
    pass


class Stage(Revision):
    stage: Literal["paused", "active", "archived"]


class Post(Revision):
    id: Id
    kind: Literal["message", "note", "brief", "assign_task", "decision", "follow_up"]
    body: str = Field(min_length=1, max_length=16000, pattern=r"^[^\x00]+$")
    recipients: list[Id] = Field(default_factory=list, max_length=16)
    quote_turn: Id | None = None
    quote_post: Id | None = None
    reply_to: Id | None = None

    @model_validator(mode="after")
    def references(self) -> Self:
        if len(set(self.recipients)) != len(self.recipients):
            raise ValueError("接收人重复")
        if sum(bool(x) for x in (self.quote_turn, self.quote_post, self.reply_to)) > 1:
            raise ValueError("一次只能引用一条消息。")
        return self
