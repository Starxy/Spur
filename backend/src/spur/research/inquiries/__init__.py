"""Commands for one bounded investigation on any local study."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from spur.research import Model
from spur.research.inquiries.delivery import Deliverables
from spur.research.toolbox import ToolSelection
from spur.validation import Identifier, Question, Source

RunId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
PROTOCOL = "inquiry/v1"
CONSENT = "local_inquiry_9"
MAX_TURNS = 9
TEAM_PROTOCOL = "inquiry/v2"
TEAM_CONSENT = "team_tools_v2"
GOAL_CONSENT = "team_goals_v3"
DEFAULT_IDLE_LIMIT = 3
TURN_RANGE = (6, 48)
CALL_RANGE = (1, 12)
IDLE_RANGE = (2, 8)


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
    modelBinding: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    parent: RunId | None = None
    materials: list[Material | Reuse] = Field(min_length=1, max_length=6)

    @property
    def digest(self):
        # Older commands had only the structured transport. Keep their idempotency keys.
        exclude = {"calling"} if getattr(self, "calling", None) == "structured" else set()
        if not self.modelBinding:
            exclude.add("modelBinding")
        if not getattr(self, "deliverables", None):
            exclude.add("deliverables")
        if getattr(self, "maxIdle", None) == DEFAULT_IDLE_LIMIT:
            exclude.add("maxIdle")
        return sha256(self.model_dump_json(exclude=exclude).encode()).hexdigest()


class TeamStart(Start):
    consent: Literal["team_tools_v2"]
    materials: list[Material | Reuse] = Field(max_length=6)
    focus: Question | None = None
    maxTurns: int = Field(default=24, ge=TURN_RANGE[0], le=TURN_RANGE[1])
    maxCalls: int = Field(default=5, ge=CALL_RANGE[0], le=CALL_RANGE[1])
    scopes: dict[Identifier, ToolSelection] = Field(default_factory=dict, max_length=30)
    online: bool = False
    calling: Literal["structured", "functions"] = "structured"
    deliverables: Deliverables = Field(default_factory=list)


class GoalStart(TeamStart):
    consent: Literal["team_goals_v3"]
    maxIdle: int = Field(default=DEFAULT_IDLE_LIMIT, ge=IDLE_RANGE[0], le=IDLE_RANGE[1])


class Stop(Model):
    action: Literal["stop"]
    id: RunId


class Resume(Model):
    action: Literal["resume"]
    id: RunId
    operationId: Identifier


command = TypeAdapter(Start | TeamStart | GoalStart | Stop | Resume)
