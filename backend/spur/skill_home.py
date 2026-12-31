"""Working copies, package reviews and publication to the skill catalog."""

import json
import os
import unicodedata
from pathlib import Path

from pydantic import ValidationError

from . import resources, starters
from . import skill_packages as packages
from .db import Problem, rows, transaction
from .models import Skill
from .starters import STARTERS as STARTERS


def starter(paths, key):
    bundle = starters.package(key)
    packages.write_new(paths, bundle.slug, bundle.files)
    for other in starters.group((key,))[1:]:
        required = starters.package(other)
        if not (paths.skills / required.slug).exists():
            packages.write_new(paths, required.slug, required.files)
    return {"slug": bundle.slug}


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


def inventory(db, keys=starters.STARTERS):
    """An edited namesake never inherits an assignment automatically."""
    saved = latest(db)
    existing = {normalized(item["name"]) for item in saved}
    linked = {normalized(item["slug"]): item for item in saved if item["slug"]}
    added, ids = {}, {}
    for key in keys:
        bundle = starters.package(key)
        old = linked.get(normalized(bundle.slug))
        if old:
            if old["sha256"] == bundle.checksum:
                ids[key] = old["id"]
            continue
        if normalized(bundle.method.name) not in existing:
            added[key] = bundle
    return ids, added


def publish(db, keys):
    ids, additions = inventory(db, keys)
    for key in keys:
        if key in ids:
            continue
        bundle = additions.get(key)
        if bundle is None:
            raise Problem(
                f"原版 ${starters.STARTERS[key]['slug']} 与同名个人版本冲突，请先核对技能目录。"
            )
        ids[key] = resources.create_skill(db, bundle.method, package=bundle)["id"]
    return [ids[k] for k in keys]


def save_method(path, key):
    """Web selection publishes the entire bundle and its exact prerequisites atomically."""
    if key not in starters.STARTERS:
        raise Problem("未找到这份技能包。")
    with transaction(path) as db:
        sid, *required = publish(db, starters.group((key,)))
        item = next(s for s in resources.catalog(db)["skills"] if s["id"] == sid)
        return {**item, "required_ids": required}


def summary(package, saved):
    by_slug = next(
        (s for s in saved if s["slug"] and normalized(s["slug"]) == normalized(package.slug)), None
    )
    by_name = next((s for s in saved if normalized(s["name"]) == normalized(package.method.name)), None)
    # A web-authored text skill can be copied into a working directory explicitly.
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
        "scripts": sum(p.startswith("scripts/") and p.endswith(".py") for p in package.files),
        "notes": package.notes,
        **packages.invocation(package.files),
        **starters.metadata(checksum),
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
    return {"root": str(root), "items": found, "omitted": omitted, "starters": starters.catalog()}


def review(paths, slug, *, checksum=None, previous=None, save=False):
    if not packages.valid_slug(slug):
        raise Problem("无效的技能目录名。")
    package = packages.load(packages.home(paths) / slug)
    with transaction(paths.database, write=save) as db:
        result = inspect_package(db, package, checksum=checksum, previous=previous, save=save)
        if save and (key := starters.BY_CHECKSUM.get(checksum)):
            result["required_ids"] = publish(db, starters.group((key,))[1:])
        return result


def inspect_package(db, package, *, checksum=None, previous=None, save=False):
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
        saved = resources.create_skill(db, form, package=package)
        return {**saved, **packages.invocation(package.files), **starters.metadata(checksum)}
    old = resources.skill_record(db, prior["id"]) if prior else {}
    before = {f["path"]: f["sha256"] for f in old.get("files", [])}
    files = []
    for item in package.manifest:
        path = item["path"]
        original = before.pop(path, None)
        state = "new" if not original else "same" if original == item["sha256"] else "changed"
        files.append({**item, "state": state, "text": packages.preview(path, package.files[path])})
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
        raise Problem("更新已有技能时请编辑原目录并核对变化。")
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
