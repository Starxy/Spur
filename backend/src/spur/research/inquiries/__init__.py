"""Commands for one bounded investigation on any local study."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from spur.research import Model
from spur.validation import Identifier, Source

RunId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
PROTOCOL = "inquiry/v1"
CONSENT = "local_inquiry_9"
MAX_TURNS = 9


class Material(Model):
    name: Source
    text: str = Field(min_length=1, max_length=65536)


class Reuse(Model):
    rev: Identifier


class Start(Model):
    action: Literal["start"]
    id: RunId
    revision: int = Field(ge=1)
    consent: Literal["local_inquiry_9"]
    parent: RunId | None = None
    materials: list[Material | Reuse] = Field(min_length=1, max_length=6)

    @property
    def digest(self):
        return sha256(self.model_dump_json().encode()).hexdigest()


class Stop(Model):
    action: Literal["stop"]
    id: RunId


class Resume(Model):
    action: Literal["resume"]
    id: RunId
    operationId: Identifier


command = TypeAdapter(Annotated[Start | Stop | Resume, Field(discriminator="action")])
