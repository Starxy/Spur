"""An opt-in synthetic group meeting. Creating the project never dispatches a turn."""

import unicodedata
from itertools import count

from pydantic import Field

from . import materials, research_case, resources, rooms, service
from .config import DEFAULT_MODELS
from .db import Problem, encode, transaction
from .models import Engine, Input, Member, Participant, Room, Runtime, Skill

KEY = "station_clocks"
TITLE = "台站时钟能否精简 · 组会示例"
GOAL = "只用已有合成材料，判断下次组会能否建议只维护一种台站时钟。"
BRIEF = research_case.QUESTION + (
    "\n\n这是一次同题会商。负责人没有原件，文献员仅有题录，数据员仅有观测字典和三张表。"
    "请发起一次专题会商，让两位同伴各自只查自己所负责的部分，提供可以在组会上转述的证据和限制。"
    "不要把其他人的材料发给同伴。收到两人的正式答复后，请让我在先按现状汇报和等补证后再汇报之间选择，"
    "列出两项方案和代价。等我答复后按我的决定提交正式文字报告。"
)


class EngineSelection(Input):
    engines: dict[str, Engine] = Field(default_factory=dict, max_length=3)


class Selection(EngineSelection):
    version: str = Field(pattern="^[a-f0-9]{64}$")
    lead: Runtime
    mixed: bool


def selected(engines, names):
    if set(engines) - set(names):
        raise Problem("示例成员已变化，请重新预览后逐人选择模型。")
    return {name: engine.model_dump() for name, engine in engines.items()}


def unused(base, names):
    for number in count(1):
        name = base if number == 1 else f"{base} {number}"
        if unicodedata.normalize("NFKC", name).casefold() not in names:
            return name


def plan(db):
    existing = db.execute("SELECT room_id FROM example_projects WHERE name=?", (KEY,)).fetchone()
    if existing:
        return {"room_id": existing["room_id"]}
    people = {p["name_key"] for p in db.execute("SELECT name_key FROM members")}
    skills = {
        unicodedata.normalize("NFKC", s["name"]).casefold()
        for s in db.execute("SELECT name FROM skills")
    }
    methods = {m["key"]: m for m in resources.methods()}
    sources = research_case.sources()
    roles = [
        ("知远", "负责人，核对证据和判据，统筹组会汇报。", "jade", "brief", "convene", None, ()),
        (
            "青禾",
            "文献员，核查先例和文献证据，标注检索范围。",
            "sky",
            "literature",
            "search_literature",
            "agy",
            (".json", ".ris"),
        ),
        (
            "方差",
            "数据员，核对共同样本和有效读数，说明排除原因。",
            "indigo",
            "coverage",
            "inspect_tables",
            "codex",
            (".md", ".csv"),
        ),
    ]
    team = []
    for name, duty, color, method, tool, runtime, extensions in roles:
        template = methods[method]
        team.append(
            {
                "name": unused("示例·" + name, people),
                "role": duty,
                "color": color,
                "runtime": runtime,
                "skill": {
                    "name": unused("示例·" + template["name"], skills),
                    "description": template["description"],
                    "body": template["body"],
                },
                "tools": [tool, "record_finding"],
                "files": [name for name in sources if name.endswith(extensions)],
            }
        )
    result = dict(
        title=TITLE, goal=GOAL, members=team, brief=BRIEF, models=DEFAULT_MODELS, sources=sources
    )
    return {**result, "version": materials.digest(encode(result).encode())}


def preview(path):
    with transaction(path, write=False) as db:
        return plan(db)


def create(path, form: Selection):
    with transaction(path) as db:
        example = plan(db)
        if "room_id" in example:
            return example
        if example["version"] != form.version:
            raise Problem("示例或同名记录已变化，请重新预览。")
        engines = selected(form.engines, [m["name"] for m in example["members"]])
        files = {
            name: materials.upload(db, name, text.encode())["id"]
            for name, text in example["sources"].items()
        }
        members = []
        for item in example["members"]:
            runtime = item["runtime"] if form.mixed and item["runtime"] else form.lead
            skill = resources.create_skill(db, Skill(**item["skill"]))
            policy = dict(skills=[skill["id"]], tools=item["tools"])
            person = service.save_member(
                db,
                Member(
                    name=item["name"],
                    role=item["role"],
                    color=item["color"],
                    **engines.get(item["name"], dict(runtime=runtime, model=DEFAULT_MODELS[runtime])),
                    **policy,
                ),
            )
            members.append(
                Participant(
                    member_id=person["id"],
                    revision=person["revision"],
                    can_ask="convene" in item["tools"],
                    materials=[files[key] for key in item["files"]],
                    **policy,
                )
            )
        room = rooms.save(
            db,
            Room(
                kind="project",
                title=TITLE,
                goal=GOAL,
                lead_id=members[0].member_id,
                members=members,
            ),
        )
        db.execute("INSERT INTO example_projects VALUES (?,?,?)", (KEY, room["id"], BRIEF))
        return {"room_id": room["id"]}
