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
