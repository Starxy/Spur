"""Versioned, user-authored methods and per-member capabilities.

The database only contains Spur resources. Never scan the user's app directories.
"""

import json
import unicodedata
from pathlib import Path

from . import desktop_folders, research_tools, skill_packages
from .db import Problem, WriteTarget, encode, new_id, now, one, rows, transaction, write_scope
from .materials import digest
from .models import Skill, Work
from .workspace import directory, regular

BUILTINS = {
    **{key: (label, info) for key, (label, info, _, _) in research_tools.TOOLS.items()},
    "record_finding": (
        "研究记录",
        "保存发现、反例和缺口。研究者可查阅，成员仅能回看本人在同一会话的记录。后续交接需另选。",
    ),
    "search_material": ("检索材料", "在已授权版本中查找原文片段。"),
    "write_output": ("保存文件", "在自己的 outputs 保存 UTF-8 文本、程序或数据。"),
    "run_python": ("运行 Python", "使用 Spur 专用 Codex 的 Windows 沙箱执行脚本，单次最多 30 秒。"),
    "read_artifact": ("读取交回件", "仅可读取本人收到的交回件或复核文件。"),
    "replay_python": (
        "复跑交回程序",
        "读完指定文件后，在空白的专用沙箱复跑原版 Python 脚本，限 30 秒。仅带入复核人获准的材料。",
    ),
    "request_review": ("安排文件复核", "仅负责人可将收到的指定版本交给其他获准成员。"),
    "convene": (
        "发起专题会商",
        "自主委托中还需允许咨询同伴。同一问题分别送给 2 至 4 位成员，每人预留一问一答，不互转答复。",
    ),
}
SKILL_INFO = "id,family,version,name,description,sha256,created_at"
MCP_INFO = "id,label,port,name,description,sha256,created_at"
LEVELS = ("off", "read", "write")

# These examples are never installed into an existing user's catalog on startup.
# A researcher can copy and edit one through the normal versioned skill editor.
METHODS = {
    "question": ["convene", "record_finding"],
    "literature": ["search_literature", "record_finding"],
    "coverage": ["inspect_tables", "record_finding"],
    "experiment": ["write_output", "run_python", "read_artifact", "replay_python"],
    "brief": ["record_finding", "read_artifact"],
    "writing": ["search_literature", "inspect_tables", "read_artifact"],
}


def methods():
    examples = []
    for key, tools in METHODS.items():
        text = Path(__file__).with_name("methods").joinpath(key + ".md").read_text("utf-8").strip()
        heading, description, _ = text.split("\n\n", 2)
        examples.append(
            {
                "key": key,
                "name": heading.removeprefix("# "),
                "description": description,
                "body": text,
                "tools": tools,
            }
        )
    return examples


def catalog(db):
    return {
        "skills": rows(
            db,
            f"""SELECT {SKILL_INFO},
                (SELECT count(*) FROM skill_package_files WHERE skill_id=s.id) AS file_count
                FROM skills s ORDER BY rowid DESC""",
        ),
        "tools": [
            *[
                {"id": key, "label": label, "description": detail}
                for key, (label, detail) in BUILTINS.items()
            ],
            *rows(db, f"SELECT {MCP_INFO} FROM mcp_tools ORDER BY rowid DESC"),
            *desktop_folders.tools(db),
        ],
    }


def policy(value):
    return {key: value[key] for key in Work.model_fields}


def with_work(row):
    settings = row.pop("settings_json", None)
    return {**Work().model_dump(), **row, **json.loads(settings or "{}")}


def can_write(member):
    return member["terminal"] == "write" or "write_output" in member.get("tools", ())


def validate(db, form: Work, person=None):
    if person and (
        LEVELS.index(form.terminal) > LEVELS.index(person["terminal"])
        or (form.environment != "standard" and form.environment != person["environment"])
        or set(form.skills) - set(person["skills"])
        or set(form.tools) - set(person["tools"])
        or set(form.save_responses) - set(person["save_responses"])
    ):
        raise Problem("课题授权不能超出成员设置，请先核对成员的工作环境。")
    families = set()
    for key in form.skills:
        skill = one(db, "SELECT family FROM skills WHERE id=?", (key,))
        if skill["family"] in families:
            raise Problem("同一项技能只能选择一个版本。")
        families.add(skill["family"])
    for tool in set(form.tools) - BUILTINS.keys():
        if tool.startswith(desktop_folders.PREFIX):
            desktop_folders.registered(db, tool, desktop_folders.DELIVERY)
            if form.terminal != "write" and "write_output" not in form.tools:
                raise Problem("写出到本机目录需要先授权保存文件或可写终端。")
        else:
            one(db, "SELECT id FROM mcp_tools WHERE id=?", (tool,))


def skill_hash(name, description, body):
    return digest(encode([name, description, body]).encode())


def create_skill(path: WriteTarget, form: Skill, *, package: skill_packages.Package | None = None):
    checksum = package.checksum if package else skill_hash(form.name, form.description, form.body)
    with write_scope(path) as db:
        family, revision = new_id(), 1
        if form.previous:
            old = one(db, "SELECT family,version FROM skills WHERE id=?", (form.previous,))
            family = old["family"]
            revision = old["version"] + 1
        source = db.execute("SELECT slug FROM skill_sources WHERE family=?", (family,)).fetchone()
        if source and (not package or source["slug"] != package.slug):
            raise Problem("请在原技能目录修改文件，核对变化后保存新版本。")
        if package and not source:
            if db.execute("SELECT 1 FROM skill_sources WHERE slug=?", (package.slug,)).fetchone():
                raise Problem("技能目录已经关联其他版本，请刷新后核对。")
            db.execute("INSERT INTO skill_sources VALUES (?,?)", (family, package.slug))
        key = unicodedata.normalize("NFKC", form.name).casefold()
        for record in rows(db, "SELECT family,name FROM skills WHERE family<>?", (family,)):
            if unicodedata.normalize("NFKC", record["name"]).casefold() == key:
                raise Problem("已有同名技能，请从原技能保存新版本。")
        latest = db.execute(
            "SELECT * FROM skills WHERE family=? ORDER BY version DESC LIMIT 1", (family,)
        ).fetchone()
        if latest:
            if latest["sha256"] == checksum:
                return {k: latest[k] for k in SKILL_INFO.split(",")}
            if latest["version"] != revision - 1:
                raise Problem("技能已有更新，请从最新版本继续。")
        sid = new_id()
        db.execute(
            "INSERT INTO skills VALUES (?,?,?,?,?,?,?,?)",
            (sid, family, revision, form.name, form.description, form.body, checksum, now()),
        )
        if package:
            db.executemany(
                "INSERT INTO skill_package_files VALUES (?,?,?)",
                [(sid, name, data) for name, data in package.files.items()],
            )
        return one(db, f"SELECT {SKILL_INFO} FROM skills WHERE id=?", (sid,))


def skill_snapshot(db, key):
    skill = one(db, "SELECT * FROM skills WHERE id=?", (key,))
    files = dict(db.execute("SELECT path,data FROM skill_package_files WHERE skill_id=?", (key,)))
    if not files:
        if skill_hash(skill["name"], skill["description"], skill["body"]) != skill["sha256"]:
            raise Problem("技能版本已损坏，无法继续。")
        return skill, {}
    source = one(db, "SELECT slug FROM skill_sources WHERE family=?", (skill["family"],))
    if skill_packages.ENTRY not in files or not all(skill_packages.valid_name(p) for p in files):
        raise Problem("技能文件清单已损坏。")
    method = skill_packages.parse(files[skill_packages.ENTRY])
    package = skill_packages.Package(source["slug"], files, method)
    if package.checksum != skill["sha256"] or any(
        skill[k] != getattr(method, k) for k in ("name", "description", "body")
    ):
        raise Problem("技能版本已损坏，无法继续。")
    return {**skill, "files": package.manifest, "slug": package.slug}, files


def skill_record(db, key):
    return skill_snapshot(db, key)[0]


def skill_name(key):
    return "spur-" + key[:16]


def skill_files(folder, member):
    return {
        folder / ".agents" / "skills" / skill_name(key) / "SKILL.md": key
        for key in member.get("skills", [])
    }


def prepare_skills(job, folder):
    files = skill_files(folder, job.member)
    with transaction(job.path, write=False) as db:
        for dest, key in files.items():
            skill, bundle = skill_snapshot(db, key)
            name = skill_name(key)
            description = f"{skill['name']} v{skill['version']}。{skill['description']}"[:1024]
            body = f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n{skill['body']}\n"
            # Only our generated header configures the native runtime. Keep the
            # original document for inspection, never activate metadata as policy.
            for relative, data in {**bundle, skill_packages.ENTRY: body.encode()}.items():
                target = dest.parent / relative
                directory(folder, *target.parent.relative_to(folder).parts)
                if target.exists():
                    if (
                        not regular(target)
                        or target.stat().st_size != len(data)
                        or target.read_bytes() != data
                    ):
                        raise Problem("工作区技能文件已变化，请重新开始会话。")
                else:
                    with target.open("xb") as stream:
                        stream.write(data)
            job.skills.append(
                {
                    "id": key,
                    "name": skill["name"],
                    "version": skill["version"],
                    "description": skill["description"],
                    "skill": name,
                    **({"package": skill["slug"], "files": len(bundle)} if bundle else {}),
                }
            )
    if files:
        job.note(
            "skill", "已装入授权技能", "、".join(f"{s['name']} v{s['version']}" for s in job.skills)
        )


def personal_tools(tools):
    return [t for t in tools if t not in ("request_review", "read_artifact", "replay_python", "convene")]


def optional_tools(person, team):
    tools = list(person.get("tools", ()))
    if "convene" in tools and (not team or "send_message" not in team["tools"]):
        tools.remove("convene")
    if person.get("skills"):
        tools.append("read_skill")
    if "record_finding" in tools:
        tools.append("recall_findings")
    if not team or not team["tools"]:
        tools = personal_tools(tools)
    elif "assign_task" not in team["tools"]:
        tools = [name for name in tools if name != "request_review"]
    else:
        tools = [name for name in tools if name != "replay_python"]
    return tools
