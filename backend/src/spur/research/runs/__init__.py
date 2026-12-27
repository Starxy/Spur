"""Local study orders. Only this explicit protocol treats score as a parse flag."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from spur.research import Model, Title
from spur.validation import Identifier, Question

RunId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Text = Annotated[str, Field(min_length=1, max_length=16000)]


class Export(Model):
    predictions: Text
    log: Text


class Group(Export):
    name: Annotated[Question, Field(max_length=24)]


class Start(Model):
    action: Literal["start"]
    id: RunId
    protocol: Literal["short_answers/v1"]
    question: Title
    expected: Text
    minimum: int = Field(ge=1, le=200)
    groups: list[Group] = Field(min_length=2, max_length=4)

    @property
    def digest(self):
        return sha256(self.model_dump_json().encode()).hexdigest()


class Action(Model):
    id: RunId
    version: int = Field(ge=1)


class Preview(Action, Export):
    action: Literal["preview"]
    taskId: Identifier

    @property
    def fingerprint(self):
        payload = self.model_dump_json(include={"id", "version", "taskId", "predictions", "log"})
        return sha256(payload.encode()).hexdigest()


class Confirm(Preview):
    action: Literal["confirm"]
    digest: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Decide(Action):
    action: Literal["decide"]
    choice: Literal["follow_up", "save"]


class Review(Action):
    action: Literal["review"]
    question: Annotated[Question, Field(max_length=300)]
    purpose: Literal["explain", "prioritize"] = "explain"
    consent: Literal["local_team_5", "team_review_5"]
    modelBinding: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Stop(Action):
    action: Literal["stop"]


class End(Action):
    action: Literal["end"]


class Resume(Action):
    action: Literal["resume"]
    operationId: Identifier


command = TypeAdapter(Annotated[
    Start | Preview | Confirm | Decide | Review | Stop | End | Resume, Field(discriminator="action"),
])
