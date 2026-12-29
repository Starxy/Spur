"""Desktop-only working copies, reviews and publication to the existing skill catalog."""

import json
import os
import unicodedata
from pathlib import Path

from pydantic import ValidationError

from . import resources
from . import skill_packages as packages
from .db import Problem, rows, transaction
from .models import Skill

STARTERS = {
    "question": ("research-question", "比较两种竞争解释，提出可改变建议的最小验证。"),
    "literature": (
        "literature-evidence",
        "先用 references/versions.md 核对题录版本、证据层级与样本独立性。多源题录可按 DOI 复算。",
    ),
    "coverage": (
        "sample-coverage",
        "请先查看 references/pairing.md，按观察字典选取联合键和结果列，再用独立脚本复算覆盖。",
    ),
    "brief": ("meeting-brief", "梳理判据、分歧、前次决定与本次证据的变化。"),
    "experiment": (
        "experiment-replay",
        "比较多次运行时，先核对 references/paired-runs.md。按数据划分和种子配对，检查差异的方向与范围。",
    ),
    "writing": ("manuscript-review", "把每条审稿意见对应到原句、证据和可替换的正文。"),
}


def starter(paths, key):
    if key not in STARTERS:
        raise Problem("未找到这份科研技能包。")
    slug, guide = STARTERS[key]
    source = next(m for m in resources.methods() if m["key"] == key)
    base = Path(__file__).with_name("methods") / key
    files = {
        f.relative_to(base).as_posix(): f.read_bytes()
        for f in sorted(base.rglob("*"))
        if f.is_file() and packages.valid_name(f.relative_to(base).as_posix())
    }
    appendix = "\n\n## 配套文件\n\n" + guide + "\n\n"
    appendix += "请按任务选读参考资料，结合原件核实。交回时按需使用模板，删掉未用的占位符。\n\n"
    appendix += "\n".join(f"- [{p}]({p})" for p in files)
    method = Skill(
        name=source["name"], description=source["description"], body=source["body"] + appendix
    )
    files[packages.ENTRY] = method_file(slug, method)
    packages.write_new(paths, slug, files)
    return {"slug": slug}


def normalized(value):
    return unicodedata.normalize("NFKC", value).casefold()


def method_file(slug, method):
    return (
        f"---\nname: {slug}\ndescription: {json.dumps(method.description, ensure_ascii=False)}\n"
        f"metadata:\n  display-name: {json.dumps(method.name, ensure_ascii=False)}\n---\n\n{method.body}\n"
    ).encode()


def latest(db):
    return rows(
        db,
        """SELECT s.id,s.name,s.family,s.version,s.sha256,m.slug
           FROM skills s LEFT JOIN skill_sources m ON s.family=m.family
           WHERE NOT EXISTS (SELECT 1 FROM skills n WHERE n.family=s.family AND n.version>s.version)""",
    )


def summary(package, saved):
    # Prefer the established working folder. A legacy single-document skill can
    # be upgraded only through a preview showing its existing name and version.
    by_slug = next(
        (s for s in saved if s["slug"] and normalized(s["slug"]) == normalized(package.slug)), None
    )
    by_name = next((s for s in saved if normalized(s["name"]) == normalized(package.method.name)), None)
    if by_name and by_name != by_slug and (by_slug or by_name["slug"]):
        raise Problem("同名技能已关联另一目录，请修改名称。")
    previous = by_slug or by_name
    if previous and previous["slug"] and previous["slug"] != package.slug:
        raise Problem("该目录和已关联的技能目录重名，请核对原文件夹。")
    checksum = package.checksum
    return {
        "slug": package.slug,
        "name": package.method.name,
        "description": package.method.description,
        "sha256": checksum,
        "count": len(package.files),
        "ignored": package.ignored,
        "scripts": sum(p.startswith("scripts/") for p in package.files),
        "previous": previous,
        "state": "new" if not previous else "same" if previous["sha256"] == checksum else "changed",
    }


def scan(paths):
    root = packages.home(paths)
    with transaction(paths.database, write=False) as db:
        saved = latest(db)
    found, omitted = [], 0
    if root.exists():
        with os.scandir(root) as entries:
            for item in entries:
                if item.name.startswith("."):
                    continue
                if (
                    not item.is_dir(follow_symlinks=False)
                    and not item.is_symlink()
                    and not item.is_junction()
                ):
                    continue
                if len(found) >= 128:
                    omitted += 1
                    continue
                try:
                    found.append(summary(packages.load(Path(item.path)), saved))
                except (OSError, Problem) as exc:
                    reason = (
                        str(exc) if isinstance(exc, Problem) else "文件暂不可读，请检查权限或重新扫描。"
                    )
                    found.append({"slug": item.name, "state": "error", "error": reason})
    found.sort(key=lambda x: x["slug"].casefold())
    starters = {key: {"slug": slug, "description": info} for key, (slug, info) in STARTERS.items()}
    return {"root": str(root), "items": found, "omitted": omitted, "starters": starters}


def review(paths, slug, *, checksum=None, previous=None, save=False):
    if not packages.valid_slug(slug):
        raise Problem("无效的技能目录名。")
    package = packages.load(packages.home(paths) / slug)
    with transaction(paths.database, write=save) as db:
        row = summary(package, latest(db))
        prior = row["previous"]
        if save:
            if checksum != row["sha256"]:
                raise Problem("预览后文件有变化，请重新核对版本。")
            if prior and row["state"] == "same":
                return resources.skill_record(db, prior["id"])
            if previous != (prior["id"] if prior else None):
                raise Problem("预览后技能已有更新，请重新核对版本。")
            form = package.method.model_copy(update={"previous": previous})
            return resources.create_skill(db, form, package=package)
        old = resources.skill_record(db, prior["id"]) if prior else {}
        before = {f["path"]: f["sha256"] for f in old.get("files", [])}
        files = []
        for item in package.manifest:
            path = item["path"]
            original = before.pop(path, None)
            state = "new" if not original else "same" if original == item["sha256"] else "changed"
            files.append({**item, "state": state, "text": packages.text(package.files[path])})
        return {**row, "files": files, "removed": sorted(before)}


def copy_saved(paths, key, slug):
    if not isinstance(key, str):
        raise Problem("请指定已保存的版本。")
    with transaction(paths.database, write=False) as db:
        info, files = resources.skill_snapshot(db, key)
    if not files:
        method = Skill(**{k: info[k] for k in ("name", "description", "body")})
        files = {packages.ENTRY: method_file(slug, method)}
    packages.write_new(paths, slug, files)
    return {"slug": slug}


def create(paths, slug, fields):
    try:
        method = Skill.model_validate(fields)
    except ValidationError:
        raise Problem("请核对方法名称、说明和正文。") from None
    if method.previous is not None:
        raise Problem("编辑旧版时请先核对原技能目录。")
    with transaction(paths.database, write=False) as db:
        if any(
            normalized(s["name"]) == normalized(method.name) for s in rows(db, "SELECT name FROM skills")
        ):
            raise Problem("已有同名技能，请从原技能更新。")
    package = packages.write_new(paths, slug, {packages.ENTRY: method_file(slug, method)})
    return review(paths, slug, checksum=package.checksum, save=True)


def command(paths, msg):
    """Paths outside Spur can only originate from the host's native folder picker."""
    action, slug = msg.get("action"), msg.get("slug")
    if action == "scan":
        return scan(paths)
    if action == "open":
        root = packages.home(paths, create=True)
        if slug is not None:
            if not packages.valid_slug(slug):
                raise Problem("请从技能列表选择目录。")
            root = root / slug
            packages.check_directory(root)
        return {"directory": str(root)}
    if action == "import":
        source = packages.load(Path(msg["directory"]))
        packages.write_new(paths, source.slug, source.files)
        return {"slug": source.slug, "ignored": source.ignored}
    if action == "copy":
        return copy_saved(paths, msg["key"], slug)
    if action == "create":
        return create(paths, slug, msg.get("method"))
    if action == "starter":
        return starter(paths, msg["key"])
    if action == "review":
        return review(paths, slug)
    if action == "save":
        return review(paths, slug, checksum=msg.get("checksum"), previous=msg.get("previous"), save=True)
    raise Problem("未识别的技能目录操作。")
