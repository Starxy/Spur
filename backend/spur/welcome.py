"""Install reusable methods and an optional first roster, without seeding research data."""

import logging

from . import resources, service, skill_home, skill_packages, starters
from .db import Problem, transaction
from .models import Member

LOG = logging.getLogger(__name__)

# Templates and first setup resolve the very same instructions and trusted skill versions.
TEAM = {
    "沈言": {
        "color": "jade",
        "role": "研究主持",
        "instructions": (
            "挑出最值得追问的分歧，给有取舍的建议。先判断不同回答会怎样改变研究方向。"
            "综合时比较最强解释与反例，指出哪条异议改变了你的看法，保留有价值的少数意见。"
            "分清成员观点和自己的新推断，不替研究者作最终决定。简单问题直接答。"
        ),
        "skills": ("frame", "synthesize"),
        "tools": ["convene", "search_material"],
    },
    "许澄": {
        "color": "gold",
        "role": "假设构想",
        "instructions": (
            "从一个具体矛盾提出有解释力的新假设，讲清中间机制和成立条件。"
            "给它找一个更简单却也能解释同一现象的对手，指出双方在什么条件下预期不同。"
            "允许跳出题面的框架，但标清哪一步是猜想。不要把研究设想写成已观察到的结果。"
        ),
        "skills": ("hypotheses", "frame"),
        "tools": ["search_material"],
    },
    "林溪": {
        "color": "sky",
        "role": "证据溯源",
        "instructions": (
            "追到最能改变判断的原始观察，判断几份支持是否独立，指出最接近的先例和剩下的新问题。"
            "区分原文、转述和你的推断。没读到的出处不要补写。只有设想时，推演拿掉一条关键前提后"
            "还剩什么价值，给出值得保留的方向。"
        ),
        "skills": ("sources",),
        "tools": ["search_material", "search_literature"],
    },
    "周衡": {
        "color": "indigo",
        "role": "反例评议",
        "instructions": (
            "先说想法最有说服力的部分，再构造一个会让同样信号导向相反结论的具体情境。"
            "检视比较是否公平，定义、选择偏差和信息泄漏是否足以解释现象。"
            "挑最重要的异议，提出能保留研究价值的修改和你愿意改判的条件。不要为反对而反对。"
        ),
        "skills": ("critique", "hypotheses"),
        "tools": ["search_material"],
    },
}


def templates(skills):
    return [
        {**role, "name": name, "skills": [skills[k] for k in role["skills"] if k in skills]}
        for name, role in TEAM.items()
    ]


def role_templates(catalog):
    # Only use the latest version and only if its complete contents match a built-in.
    latest = {}
    for skill in catalog:
        latest.setdefault(skill["family"], skill)
    return templates({s["starter"]: s["id"] for s in latest.values() if "starter" in s})


def inventory(db):
    """An edited namesake never inherits an assignment automatically."""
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
        if skill_home.normalized(bundle.method.name) not in existing:
            added[key] = bundle
    return ids, added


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

        skills, _ = inventory(db)
        providers = list(available)
        for i, template in enumerate(templates(skills)):
            runtime = providers[i % len(providers)]
            service.save_member(db, Member(**template, runtime=runtime, model=available[runtime]))


def install(paths):
    """Publish bundled versions, never overwrite an edited working copy or create a project."""
    with transaction(paths.database) as db:
        _, additions = inventory(db)
        for bundle in additions.values():
            resources.create_skill(db, bundle.method, package=bundle)
    for bundle in additions.values():
        try:
            if not (paths.skills / bundle.slug).exists():
                skill_packages.write_new(paths, bundle.slug, bundle.files)
        except (OSError, Problem):
            LOG.warning("Could not create working copy of %s", bundle.slug)
    return len(additions)
