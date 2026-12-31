"""Versioned, user-authored methods and per-member capabilities.

The database only contains Spur resources. Never scan the user's app directories.
"""

import json
import re
import unicodedata
from functools import lru_cache

from . import desktop_folders, mcp_servers, python_env, research_tools, skill_packages, starters
from .db import Problem, WriteTarget, encode, new_id, now, one, rows, transaction, write_scope
from .materials import digest
from .models import Skill, Work
from .workspace import directory, regular

BUILTINS = {
    **{
        key: (label, info)
        for key, (label, info, _, _) in research_tools.TOOLS.items()
        if key != "search_library"
    },
    "record_finding": (
        "研究记录",
        "保存发现、反例和缺口。研究者可查阅，成员仅能回看本人在同一会话的记录。后续交接需另选。",
    ),
    "search_material": (
        "检索材料",
        "在授权版本中查找原文。课题委托还可跨附件与指定资料集检索，不联网。",
    ),
    "write_output": ("保存文件", "在自己的 outputs 保存 UTF-8 文本、程序或数据。"),
    "read_output": (
        "读取生成的文件",
        "读取本次会话中自己生成的文本文件，或从 Office、PDF 文件中提取文字，并核对文件版本。",
    ),
    "run_python": ("运行 Python", "使用 Spur 专用 Codex 的 Windows 沙箱执行脚本，单次最多 30 秒。"),
    "read_artifact": ("读取已提交的文件", "仅限已发送给本人的结果附件和送审文件。"),
    "replay_python": (
        "重新运行送审脚本",
        "读完指定文件后，在独立沙箱中重新运行原版 Python 脚本，限 30 秒。只能使用复核人有权查看的材料。",
    ),
    "request_review": ("安排文件复核", "仅负责人可将收到的指定版本交给其他获准成员。"),
    "convene": (
        "发起专题会商",
        "自主委托中还需允许咨询其他成员。同一问题分别送给 2 至 4 位成员，每人预留一问一答，不互转答复。",
    ),
}
SKILL_INFO = """SELECT id,family,version,name,description,sha256,created_at,
    (SELECT slug FROM skill_sources m WHERE m.family=s.family AND EXISTS(
      SELECT 1 FROM skill_package_files WHERE skill_id=s.id)) AS slug,
    (SELECT count(*) FROM skill_package_files WHERE skill_id=s.id) AS file_count,
    (SELECT count(*) FROM skill_package_files WHERE skill_id=s.id AND
      (path LIKE 'references/%' OR path LIKE 'core/%' OR path LIKE 'journal-formats/%')) AS reference_count,
    (SELECT count(*) FROM skill_package_files WHERE skill_id=s.id AND path LIKE 'scripts/%.py') AS script_count,
    (SELECT count(*) FROM skill_package_files WHERE skill_id=s.id AND path LIKE 'assets/%') AS asset_count
    FROM skills s"""
LEVELS = ("off", "read", "write")


def methods():
    examples = []
    for key in starters.STARTERS:
        bundle = starters.package(key)
        method = bundle.method
        examples.append(
            {
                "key": key,
                "name": method.name,
                "description": method.description,
                "body": method.body,
                "title": starters.STARTERS[key]["title"],
                "summary": starters.STARTERS[key]["description"],
                "upstream": starters.metadata(bundle.checksum)["upstream"],
                "file_count": len(bundle.files),
                "dependencies": starters.dependencies(key),
                "tools": [],
            }
        )
    return examples


@lru_cache(maxsize=128)
def catalog_metadata(data):
    try:
        info = skill_packages.invocation({skill_packages.AGENTS: data})
        return {
            k: info[k] for k in ("display_name", "short_description", "explicit_only") if info.get(k)
        }
    except Problem:
        # The catalog remains accessible if a stored copy breaks. Loading the
        # affected version still requires its full integrity and policy checks.
        return {"explicit_only": True}


def catalog(db):
    skills = rows(db, SKILL_INFO + " ORDER BY rowid DESC")
    siblings = {
        key: skill_packages.sibling_names(body)
        for key, body in db.execute("SELECT id,body FROM skills WHERE instr(body,'](../') > 0")
    }
    metadata = {
        record["skill_id"]: catalog_metadata(record["data"])
        for record in db.execute(
            "SELECT skill_id,data FROM skill_package_files WHERE path=?", (skill_packages.AGENTS,)
        )
    }
    for skill in skills:
        skill.update(metadata.get(skill["id"], {}))
        if linked := siblings.get(skill["id"]):
            skill["related_slugs"] = linked
        skill.update(starters.metadata(skill["sha256"]))
    return {
        "skills": skills,
        "servers": mcp_servers.catalog(db),
        "tools": [
            *[
                {"id": key, "label": label, "description": detail}
                for key, (label, detail) in BUILTINS.items()
            ],
            *desktop_folders.tools(db),
        ],
    }


def policy(value):
    return {key: value[key] for key in Work.model_fields}


def with_work(row):
    settings = row.pop("settings_json", None)
    return {**Work().model_dump(), **row, **json.loads(settings or "{}")}


def can_write(member):
    return (
        member.get("native_tools")
        or member["terminal"] == "write"
        or "write_output" in member.get("tools", ())
    )


def validate(db, form: Work, person=None):
    if person and (
        LEVELS.index(form.terminal) > LEVELS.index(person["terminal"])
        or (form.environment != "standard" and form.environment != person["environment"])
        or set(form.skills) - set(person["skills"])
        or set(form.tools) - set(person["tools"])
    ):
        raise Problem("课题授权不能超出成员设置，请先核对成员的工作环境。")
    families, bundled = set(), set()
    for key in form.skills:
        skill = one(db, "SELECT family,sha256 FROM skills WHERE id=?", (key,))
        if skill["family"] in families:
            raise Problem("同一项技能只能选择一个版本。")
        families.add(skill["family"])
        if name := starters.BY_CHECKSUM.get(skill["sha256"]):
            bundled.add(name)
    missing = set(starters.group(bundled)) - bundled
    if missing:
        names = "、".join("$" + starters.STARTERS[k]["slug"] for k in sorted(missing))
        raise Problem("请同时选择内置技能依赖的原版技能 " + names + "。")
    for tool in set(form.tools) - BUILTINS.keys():
        if tool.startswith(mcp_servers.PREFIX):
            one(db, "SELECT id FROM mcp_servers WHERE id=?", (tool,))
        elif tool.startswith(desktop_folders.PREFIX):
            desktop_folders.registered(db, tool, desktop_folders.DELIVERY)
            if form.terminal != "write" and "write_output" not in form.tools:
                raise Problem("导出到本机目录前，请先允许成员保存文件或使用可写终端。")
        else:
            raise Problem("未找到已登记的工具或服务。")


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
            SKILL_INFO + " WHERE family=? ORDER BY version DESC LIMIT 1", (family,)
        ).fetchone()
        if latest:
            if latest["sha256"] == checksum:
                return dict(latest)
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
        return one(db, SKILL_INFO + " WHERE id=?", (sid,))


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
    return {
        **skill,
        "files": package.manifest,
        "file_count": len(files),
        "slug": package.slug,
        "notes": package.notes,
        **skill_packages.invocation(files),
        **starters.metadata(package.checksum),
    }, files


def skill_record(db, key):
    return skill_snapshot(db, key)[0]


def skill_name(key):
    return "spur-" + key[:16]


def mentioned(body, slug):
    return bool(
        slug and re.search(r"(?<![A-Za-z0-9_$-])\$" + re.escape(slug) + r"(?![a-zA-Z0-9_-])", body)
    )


def shared_references(db, granted):
    """Only a verified Nature owner plus its granted library can use passive references."""
    return any(
        "shared" in starters.STARTERS[name].get("requires", ())
        for (sha,) in db.execute(
            "SELECT sha256 FROM skills WHERE id IN (SELECT value FROM json_each(?))", (encode(granted),)
        )
        if (name := starters.BY_CHECKSUM.get(sha))
    )


def skill_for_turn(db, key, turn, *, attachments=(), granted=()):
    info, files = skill_snapshot(db, key)
    if info.get("explicit_only") and not mentioned(
        one(db, "SELECT body FROM turns WHERE id=?", (turn,))["body"], info["slug"]
    ):
        if (
            attachments
            and starters.BY_CHECKSUM.get(info["sha256"]) == "shared"
            and all(p.startswith(("core/", "journal-formats/")) for p in attachments)
            and shared_references(db, granted)
        ):
            return info, files
        raise Problem("请在当前消息中输入 $" + info["slug"] + " 来指定这项技能。")
    return info, files


def manual_skills(db, granted):
    if not granted:
        return {}
    return {
        key: slug
        for key, slug, config in db.execute(
            """SELECT s.id,m.slug,a.data FROM skills s JOIN skill_sources m ON m.family=s.family
               JOIN skill_package_files a ON a.skill_id=s.id AND a.path=?
               WHERE s.id IN (SELECT value FROM json_each(?))""",
            (skill_packages.AGENTS, encode(granted)),
        )
        if catalog_metadata(config).get("explicit_only")
    }


def needs_skill_reader(db, person, body):
    if not person.get("native_tools") or not person.get("skills") or "$" not in body:
        return False
    return any(mentioned(body, slug) for slug in manual_skills(db, person["skills"]).values())


def related_skills(db, current, granted, turn):
    """Map references to already granted ids, without loading any sibling content."""
    starter = starters.BY_CHECKSUM.get(current["sha256"])
    links = (
        starters.dependencies(starter, related=True)
        if starter
        else skill_packages.sibling_names(current["body"])
    )
    if not links:
        return []
    available = rows(
        db,
        """SELECT m.slug, s.id, s.version, s.sha256, a.data
           FROM skills s JOIN skill_sources m ON s.family=m.family
           JOIN skill_package_files f ON f.skill_id=s.id AND f.path=?
           LEFT JOIN skill_package_files a ON a.skill_id=s.id AND a.path=?
           WHERE s.id IN (SELECT value FROM json_each(?)) AND s.id<>?""",
        (skill_packages.ENTRY, skill_packages.AGENTS, encode(granted), current["id"]),
    )
    body = one(db, "SELECT body FROM turns WHERE id=?", (turn,))["body"]
    by_name = {}
    for row in available:
        slug = row["slug"]
        if slug not in links:
            continue
        other = starters.BY_CHECKSUM.get(row["sha256"])
        if starter and not other:
            continue
        item = {"package": slug, "id": row["id"], "version": row["version"]}
        if (
            row["data"]
            and catalog_metadata(row["data"]).get("explicit_only")
            and not mentioned(body, slug)
        ):
            if not starter or other != "shared":
                continue
            item["references_only"] = True
        by_name[slug] = item
    return [by_name[slug] for slug in links if slug in by_name]


def skill_path(folder, name):
    return folder / ".agents" / "skills" / name / skill_packages.ENTRY


def native_skills(job):
    # Both runtimes reuse the role and workspace across messages. A manual
    # package is therefore always delivered via the per-turn MCP tools.
    return [s["skill"] for s in job.skills if not s.get("explicit_only")]


def native_files(name, skill, bundle):
    if skill["sha256"] in starters.BY_CHECKSUM:
        return bundle
    # Keep user metadata inert. Only a pinned, byte-verified package can use its
    # upstream name and header in the runtime's native discovery directory.
    description = f"{skill['name']} v{skill['version']}。{skill['description']}"[:1024]
    body = f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n{skill['body']}\n"
    files = {**bundle, skill_packages.ENTRY: body.encode()}
    files.pop(skill_packages.AGENTS, None)
    return files


def stage_skill(folder, root, files):
    for relative, data in files.items():
        target = root / relative
        directory(folder, *target.parent.relative_to(folder).parts)
        if target.exists():
            if not regular(target) or target.stat().st_size != len(data) or target.read_bytes() != data:
                raise Problem("工作区技能文件已变化，请重新开始会话。")
        else:
            with target.open("xb") as stream:
                stream.write(data)


def prepare_skills(job, folder):
    granted = job.member.get("skills", [])
    with transaction(job.path, write=False) as db:
        for key in granted:
            skill, bundle = skill_snapshot(db, key)
            starter = starters.BY_CHECKSUM.get(skill["sha256"])
            name = skill["slug"] if starter else skill_name(key)
            dest = skill_path(folder, name)
            explicit = mentioned(job.body, skill.get("slug"))
            if skill.get("explicit_only"):
                if starter == "shared" and shared_references(db, granted):
                    if dest.exists():
                        raise Problem("共享参考目录中出现了可调用入口，请重新开始会话。")
                    refs = {
                        p: b for p, b in bundle.items() if p.startswith(("core/", "journal-formats/"))
                    }
                    stage_skill(folder, dest.parent, refs)
                elif dest.parent.exists():
                    raise Problem("工作区仍保留需要手动指定的技能副本，请重新开始会话。")
                if not explicit:
                    continue
            else:
                stage_skill(folder, dest.parent, native_files(name, skill, bundle))
                if starter == "synthesize" and job.native_tools:
                    launcher = python_env.BRAINSTORM_LAUNCHER
                    stage_skill(folder, folder / ".agents", {launcher.name: launcher.read_bytes()})
            job.skills.append(
                {
                    "id": key,
                    "name": skill["name"],
                    "version": skill["version"],
                    "description": skill["description"],
                    "skill": name,
                    **({"starter": starter} if starter else {}),
                    **({"requested": True} if explicit else {}),
                    **({"explicit_only": True} if skill.get("explicit_only") else {}),
                    **({"package": skill["slug"], "files": len(bundle)} if bundle else {}),
                }
            )
    if job.skills:
        job.note(
            "skill", "已装入授权技能", "、".join(f"{s['name']} v{s['version']}" for s in job.skills)
        )


def personal_tools(tools):
    return [t for t in tools if t not in ("request_review", "read_artifact", "replay_python", "convene")]


def session_tools(person, kind, *, consult, material_count):
    tools = list(person["tools"])
    if (
        kind in ("brief", "assign_task")
        and "search_material" in tools
        and (person.get("library") or material_count > 1)
    ):
        tools.append("search_library")
    if kind != "brief":
        return personal_tools(tools)
    return tools if consult else [name for name in tools if name != "convene"]


def optional_tools(person, team):
    tools = [name for name in person.get("tools", ()) if not name.startswith(mcp_servers.PREFIX)]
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


def shared_workspace(team, directory):
    return bool(directory and directory["access"] == "write" and team and not team["tools"])


def native_tool(name, has_materials):
    # Native file writes and skill discovery don't need a second tool. Keep
    # explicitly granted research tools that record evidence against a version.
    if name in (*research_tools.TOOLS, "search_material", "record_finding", "recall_findings"):
        return has_materials
    return name.startswith(desktop_folders.PREFIX) or name in (
        "read_output",
        "run_python",
        "read_artifact",
        "request_review",
        "replay_python",
        "convene",
    )


def turn_tools(person, team, directory, has_materials):
    from . import room_files

    optional = optional_tools(person, team)
    cooperation = team["tools"] if team else []
    shared = person.get("native_tools") and shared_workspace(team, directory)
    if person.get("native_tools"):
        sources = has_materials or bool(person.get("library"))
        optional = [t for t in optional if native_tool(t, sources)]
        if person.get("manual_skill"):
            optional.append("read_skill")
    reader = not person.get("native_tools") or (shared and has_materials) or "search_library" in optional
    return [
        *(["read_material"] if reader else []),
        *cooperation,
        *optional,
        *(() if shared else room_files.tools(directory)),
    ]
