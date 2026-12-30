"""Initial workbench contents. Local data only, no calls to model services."""

import logging

from pydantic import Field

from . import (
    design_case,
    example,
    materials,
    resources,
    rooms,
    service,
    skill_home,
    skill_packages,
    starters,
)
from .config import DEFAULT_MODELS
from .db import Problem, encode, transaction
from .materials import digest
from .models import Member, Participant, Room
from .wire import cli_path

LOG = logging.getLogger(__name__)

# Project rights are narrower than the members' individual tools. No directory,
# terminal, network connector or existing user material is shared by the example.
TEAM = {
    "Miles": {
        "color": "jade",
        "role": "研究规划",
        "instructions": "先弄清这次要作的决定与约束。简单任务直接交付。多人参与时按专长分工，核对依据，保留分歧和下一步。",
        "personal": ("schedule", "decide", "deliver", "compare", "contrast"),
        "tools": ["convene", "record_finding", "search_material"],
    },
    "Nora": {
        "color": "indigo",
        "role": "统计方法审查",
        "instructions": "审查研究设计、比较条件与统计假设。优先查可能推翻结论的证据，引用时标明原文位置和缺口。",
        "personal": ("compare", "decide", "deliver", "quantity", "contrast", "claim"),
        "tools": ["search_material", "search_literature", "record_finding"],
    },
    "Zoe": {
        "color": "sky",
        "role": "数据分析",
        "instructions": "核对输入版本、配对键与分母。优先用可复算程序检查数字并举反例。交回时给出计算依据、产物和限制。",
        "personal": (
            "summary",
            "decide",
            "schedule",
            "deliver",
            "compare",
            "quantity",
            "contrast",
            "office",
        ),
        "tools": ["inspect_tables", "record_finding", "write_output", "read_output", "run_python"],
    },
}


class Selection(example.EngineSelection):
    version: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


def inventory(db):
    """Plan missing packages. Never enlist an edited namesake as trusted sample code."""
    saved = skill_home.latest(db)
    existing = {skill_home.normalized(item["name"]) for item in saved}
    linked = {skill_home.normalized(item["slug"]): item for item in saved if item["slug"]}
    added, ids = {}, {}
    for key in starters.STARTERS:
        bundle = starters.package(key)
        old = linked.get(skill_home.normalized(bundle.slug))
        if old:
            if old["sha256"] == bundle.checksum:
                ids[key] = old["id"]
            continue
        if skill_home.normalized(bundle.method.name) in existing:
            continue
        added[key] = bundle
    return ids, added


def settings(runtime=None, mixed=None, python=None):
    codex, agy = bool(cli_path("codex")), bool(cli_path("agy"))
    return (
        runtime or ("agy" if agy and not codex else "codex"),
        codex and agy if mixed is None else mixed,
        codex if python is None else python,
    )


def roster(db, runtime, mixed, python, case):
    used = {p[0] for p in db.execute("SELECT name_key FROM members")}
    for name, role in TEAM.items():
        label = name
        duty, skills, files = case.ASSIGNMENTS[name]
        personal = tuple(k for k in role["personal"] if k not in skills)
        role = {**role, "duty": duty, "skills": skills, "files": files, "personal": personal}
        if case is design_case and name.casefold() in used:
            label = {"Miles": "Owen", "Nora": "Iris", "Zoe": "Maya"}[name]
        provider = "agy" if mixed and name == "Nora" else runtime
        tools = [t for t in role["tools"] if python or t != "run_python"]
        yield name, role, example.unused(label, used), provider, tools


def describe(db, ids, additions, runtime, mixed, python, case):
    available = ids.keys() | additions.keys()
    bundles = {key: starters.package(key) for key in starters.STARTERS if key in available}
    people = list(roster(db, runtime, mixed, python, case))
    plan = {
        "title": case.TITLE,
        "goal": case.GOAL,
        "brief": case.BRIEF,
        "sources": case.sources(),
        "install": [b.method.name for b in additions.values()],
        "members": [
            {
                "name": label,
                "color": role["color"],
                "duty": role["duty"],
                "runtime": provider,
                "model": DEFAULT_MODELS[provider],
                "tools": tools,
                "files": role["files"],
                "skills": [bundles[k].method.name for k in role["skills"] if k in bundles],
                "personal": [bundles[k].method.name for k in role["personal"] if k in bundles],
            }
            for _, role, label, provider, tools in people
        ],
    }
    if case is design_case:
        plan["questions"] = case.plan({key: label for key, _, label, _, _ in people})
        plan["notes"] = [case.PROJECT_NOTE, case.QUESTION_NOTE]
    manifest = {k: b.checksum for k, b in bundles.items()}
    return {**plan, "version": digest(encode([plan, manifest, ids]).encode())}


def existing(db, case):
    row = db.execute("SELECT room_id FROM example_projects WHERE name=?", (case.KEY,)).fetchone()
    return row[0] if row else None


def preview(paths, case=design_case):
    with transaction(paths.database, write=False) as db:
        if room := existing(db, case):
            return {"room_id": room}
        return describe(db, *inventory(db), *settings(), case)


def team(db, skills, runtime, mixed, python, case, engines):
    files = {
        name: materials.upload(db, name, data.encode())["id"] for name, data in case.sources().items()
    }
    participants = []
    owners = {}
    for name, role, label, provider, tools in roster(db, runtime, mixed, python, case):
        work = dict(
            tools=tools,
            environment="python" if "run_python" in tools else "standard",
            skills=[skills[k] for k in role["skills"] if k in skills],
        )
        personal = [skills[k] for k in role["personal"] if k in skills]
        person = service.save_member(
            db,
            Member(
                name=label,
                color=role["color"],
                role=role["role"],
                instructions=role["instructions"],
                **engines.get(label, dict(runtime=provider, model=DEFAULT_MODELS[provider])),
                **{**work, "skills": [*work["skills"], *personal]},
            ),
        )
        owners[name] = person["id"]
        participants.append(
            Participant(
                member_id=person["id"],
                revision=person["revision"],
                duty=role["duty"],
                materials=[files[key] for key in role["files"]],
                can_ask=name == "Miles",
                **work,
            )
        )
    project = rooms.save(
        db,
        Room(
            kind="project",
            title=case.TITLE,
            goal=case.GOAL,
            lead_id=participants[0].member_id,
            members=participants,
        ),
    )
    if case is design_case:
        case.seed(db, project, owners)
    db.execute("INSERT INTO example_projects VALUES (?,?,?)", (case.KEY, project["id"], case.BRIEF))
    return project["id"]


def first_team(paths, checks):
    """Use the verified catalog once. A retry or a later sign-in never edits a roster."""
    with transaction(paths.database) as db:
        if db.execute("SELECT 1 FROM members LIMIT 1").fetchone():
            return
        available = {}
        for name in ("codex", "agy"):
            check = checks.get(name, {})
            if (
                check.get("state") != "ready"
                or check.get("checking")
                or check.get("error")
                or not check.get("models")
            ):
                continue
            models = check["models"]
            preferred = check.get("suggested")
            if not any(m["id"] == preferred for m in models):
                preferred = next((m["id"] for m in models if m["default"]), models[0]["id"])
            available[name] = preferred
        if not available:
            raise Problem("请先连接 Codex 或 Antigravity，再开始使用。")

        runtime = "codex" if "codex" in available else "agy"
        python = "codex" in available and bool(checks["codex"].get("python"))
        options = (runtime, len(available) == 2, python, design_case)
        engines = {
            label: {"runtime": provider, "model": available[provider]}
            for _, _, label, provider, _ in roster(db, *options)
        }
        skills, _ = inventory(db)
        team(db, skills, *options, engines)


def install(
    paths,
    *,
    skills_only=False,
    request_team=False,
    runtime=None,
    mixed=None,
    python=None,
    version=None,
    case=design_case,
    engines=None,
):
    """Seed a new account once. Existing rosters enroll only at the user's request."""
    options = settings(runtime, mixed, python) if not skills_only else ()
    with transaction(paths.database) as db:
        room = existing(db, case)
        if room and request_team:
            return {"room_id": room, "added": 0}
        skills, additions = inventory(db)
        if version is not None and describe(db, skills, additions, *options, case)["version"] != version:
            raise Problem("成员、技能或运行环境已变化，请重新预览示例。")
        selections = {}
        if engines:
            if not request_team or version is None:
                raise Problem("请先预览示例和分工，再指定模型。")
            selections = example.selected(
                Selection(engines=engines).engines, [entry[2] for entry in roster(db, *options, case)]
            )
        for key, bundle in additions.items():
            skills[key] = resources.create_skill(db, bundle.method, package=bundle)["id"]
        if (
            not skills_only
            and not room
            and (request_team or not db.execute("SELECT 1 FROM members LIMIT 1").fetchone())
        ):
            room = team(db, skills, *options, case, selections)
    # Editing a home copy must never affect the version just granted. An
    # unavailable home directory should not make existing work inaccessible.
    for bundle in additions.values():
        try:
            if not (paths.skills / bundle.slug).exists():
                skill_packages.write_new(paths, bundle.slug, bundle.files)
        except (OSError, Problem):
            LOG.warning("Could not create working copy of %s", bundle.slug)
    return {"room_id": room, "added": len(additions)}
