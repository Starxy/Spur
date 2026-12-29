"""Initial workbench contents. Local data only, no calls to model services."""

import logging
import shutil

from . import (
    example,
    materials,
    reading_case,
    resources,
    rooms,
    service,
    skill_home,
    skill_packages,
    starters,
)
from .config import DEFAULT_MODELS
from .db import Problem, transaction
from .models import Member, Participant, Room

LOG = logging.getLogger(__name__)

# Project rights are narrower than the members' individual tools. No directory,
# terminal, network connector or existing user material is shared by the example.
TEAM = {
    "Miles": {
        "color": "jade",
        "role": "研究规划",
        "instructions": "先弄清这次要作的决定与约束。简单任务直接交付。多人参与时按专长分工，核对依据，保留分歧和下一步。",
        "duty": "负责组会，汇总两种读法的取舍，给出回查条件。",
        "skills": ("question", "brief", "writing"),
        "personal": ("schedule", "decide", "deliver", "compare"),
        "tools": ["convene", "record_finding", "search_material"],
        "files": ("组会约定.md",),
    },
    "Nora": {
        "color": "indigo",
        "role": "统计方法审查",
        "instructions": "审查研究设计、比较条件与统计假设。优先查可能推翻结论的证据，引用时标明原文位置和缺口。",
        "duty": "核对判据、原文、反例和限制条件，区分题录与实际证据。",
        "skills": ("literature", "evidence", "question"),
        "personal": ("compare", "decide", "deliver"),
        "tools": ["search_material", "search_literature", "record_finding"],
        "files": (
            "组会约定.md",
            "逐句原文.md",
            "合成题录.json",
            "标注判据.csv",
            "邻近五句.csv",
            "回引五句.csv",
        ),
    },
    "Zoe": {
        "color": "sky",
        "role": "数据分析",
        "instructions": "核对输入版本、配对键与分母。优先用可复算程序检查数字并举反例。交回时给出计算依据、产物和限制。",
        "duty": "独立复算两份选句表的逐篇变化与复测覆盖，保留计算结果。",
        "skills": ("coverage", "experiment", "evidence"),
        "personal": ("summary", "decide", "schedule", "deliver", "compare"),
        "tools": ["inspect_tables", "record_finding", "write_output", "read_output", "run_python"],
        "files": ("组会约定.md", "标注判据.csv", "邻近五句.csv", "回引五句.csv"),
    },
}


def catalog(db):
    """Install only absent packages. Never enlist an edited namesake as trusted sample code."""
    saved = skill_home.latest(db)
    existing = {skill_home.normalized(item["name"]) for item in saved}
    linked = {skill_home.normalized(item["slug"]): item for item in saved if item["slug"]}
    added, ids = [], {}
    for key in starters.STARTERS:
        bundle = starters.package(key)
        old = linked.get(skill_home.normalized(bundle.slug))
        if old:
            if old["sha256"] == bundle.checksum:
                ids[key] = old["id"]
            continue
        if skill_home.normalized(bundle.method.name) in existing:
            continue
        ids[key] = resources.create_skill(db, bundle.method, package=bundle)["id"]
        added.append(bundle)
    return ids, added


def team(db, skills, runtime, mixed, python):
    used = {p[0] for p in db.execute("SELECT name_key FROM members")}
    files = {
        name: materials.upload(db, name, data.encode())["id"]
        for name, data in reading_case.sources().items()
    }
    participants = []
    for name, role in TEAM.items():
        provider = "agy" if mixed and name == "Nora" else runtime
        tools = role["tools"]
        if not python:
            tools = [t for t in tools if t != "run_python"]
        work = dict(
            tools=tools,
            environment="python" if "run_python" in tools else "standard",
            skills=[skills[k] for k in role["skills"] if k in skills],
        )
        personal = [skills[k] for k in role["personal"] if k in skills]
        person = service.save_member(
            db,
            Member(
                name=example.unused(name, used),
                color=role["color"],
                role=role["role"],
                instructions=role["instructions"],
                runtime=provider,
                model=DEFAULT_MODELS[provider],
                **{**work, "skills": [*work["skills"], *personal]},
            ),
        )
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
            title=reading_case.TITLE,
            goal=reading_case.GOAL,
            lead_id=participants[0].member_id,
            members=participants,
        ),
    )
    brief = reading_case.BRIEF
    if not python or "evidence" not in skills:
        brief = brief.replace("用获准的出处核对脚本", "")
    db.execute("INSERT INTO example_projects VALUES (?,?,?)", (reading_case.KEY, project["id"], brief))
    return project["id"]


def install(paths, *, request_team=False, runtime=None, mixed=None, python=None):
    """Seed a new account once. Existing rosters enroll only at the user's request."""
    has_codex = bool(shutil.which("codex"))
    has_agy = bool(shutil.which("agy"))
    runtime = runtime or ("agy" if has_agy and not has_codex else "codex")
    if mixed is None:
        mixed = has_codex and has_agy
    if python is None:
        python = has_codex
    with transaction(paths.database) as db:
        skills, additions = catalog(db)
        saved = db.execute(
            "SELECT room_id FROM example_projects WHERE name=?", (reading_case.KEY,)
        ).fetchone()
        room = saved[0] if saved else None
        if not room and (request_team or not db.execute("SELECT 1 FROM members LIMIT 1").fetchone()):
            room = team(db, skills, runtime, mixed, python)
    # Editing a home copy must never affect the version just granted. An
    # unavailable home directory should not make existing work inaccessible.
    for bundle in additions:
        try:
            if not (paths.skills / bundle.slug).exists():
                skill_packages.write_new(paths, bundle.slug, bundle.files)
        except (OSError, Problem):
            LOG.warning("Could not create working copy of %s", bundle.slug)
    return {"room_id": room, "added": len(additions)}
