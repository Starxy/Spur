"""Preview selected skill folders and ZIPs in memory. Never unpack an archive to disk."""

import base64
import binascii
import io
import stat
import zipfile
import zlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from . import resources, skill_home
from . import skill_packages as packages
from .db import Problem, transaction
from .materials import safe_name
from .models import Id

MAX_ENTRIES = 512
MAX_SKILLS = 32
MAX_BATCH = 12 * 1024 * 1024


class File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=1, max_length=400)
    data: str


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    slug: str = Field(min_length=1, max_length=64)
    checksum: str = Field(pattern="^[a-f0-9]{64}$")
    previous: Id | None = None


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    archive: str | None = None
    files: list[File] | None = Field(default=None, min_length=1, max_length=MAX_ENTRIES)
    selected: list[Selection] | None = Field(default=None, min_length=1, max_length=MAX_SKILLS)


def decode(value):
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise Problem("无法读取技能文件，请重新选择原件。") from None


def safe_path(name):
    if (
        not name
        or len(name) > 400
        or len(name.split("/")) > 10
        or not all(safe_name(p) for p in name.split("/"))
    ):
        raise Problem("包内文件路径无效，请移除绝对路径、隐藏文件和目录跳转。")


def unzip(value):
    try:
        with zipfile.ZipFile(io.BytesIO(decode(value))) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_BATCH:
                raise Problem("压缩包超过 512 项或展开后超过 12 MiB，请分批导入。")
            for entry in entries:
                if (
                    "\x00" in entry.orig_filename
                    or "\\" in entry.orig_filename
                    or entry.flag_bits & 1
                    or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
                ):
                    raise Problem("只支持普通 ZIP 文件，请移除链接、加密项和特殊路径。")
                if entry.is_dir():
                    safe_path(entry.filename[:-1])
                    continue
                safe_path(entry.filename)
                if entry.file_size > packages.MAX_BINARY:
                    raise Problem("压缩包内单份文件不能超过 4 MiB。")
                with archive.open(entry) as stream:
                    data = stream.read(packages.MAX_BINARY + 1)
                    if len(data) != entry.file_size:
                        raise Problem("文件与压缩包目录不匹配。")
                yield entry.filename, data
    except (
        zipfile.BadZipFile,
        EOFError,
        UnicodeError,
        ValueError,
        NotImplementedError,
        RuntimeError,
        zlib.error,
        OSError,
    ):
        raise Problem("无法读取这个 ZIP，请检查压缩格式和文件完整性。") from None


def bundles(request):
    if (request.archive is None) == (request.files is None):
        raise Problem("请选择一个 ZIP 或一组目录文件。")
    source = (
        unzip(request.archive)
        if request.archive is not None
        else ((f.path, decode(f.data)) for f in request.files)
    )
    files, names = {}, set()
    total = 0
    for name, data in source:
        safe_path(name)
        norm = skill_home.normalized(name)
        if norm in names:
            raise Problem(f"重复的文件路径。{name}")
        names.add(norm)
        total += len(data)
        if total > MAX_BATCH:
            raise Problem("请分批导入，展开后最多 12 MiB。")
        files[name] = data
    roots = sorted(p.removesuffix(packages.ENTRY) for p in files if p.split("/")[-1] == packages.ENTRY)
    if not roots or len(roots) > MAX_SKILLS:
        raise Problem("请选择包含 1 至 32 个 SKILL.md 的文件夹或 ZIP。")
    if any(a.startswith(b) for a, b in zip(roots[1:], roots, strict=False)):
        raise Problem("请分开导入嵌套的技能目录。")
    result, seen, ignored = {}, set(), len(files)
    for prefix in roots:
        selected = {}
        for name, data in files.items():
            if not name.startswith(prefix):
                continue
            relative = name[len(prefix) :]
            if relative.split("/")[
                0
            ] not in packages.FOLDERS | packages.ROOT_FILES or "__pycache__" in relative.split("/"):
                continue
            if not packages.valid_name(relative):
                raise Problem(f"不支持这个技能文件。{name}")
            packages.validate_data(relative, data)
            selected[relative] = data
        if len(selected) > packages.MAX_FILES or sum(map(len, selected.values())) > packages.MAX_TOTAL:
            raise Problem("单项技能限 64 个文件、合计 6 MiB。")
        if any(parent.as_posix() in selected for name in selected for parent in Path(name).parents):
            raise Problem("文件名与目录名冲突。")
        ignored -= len(selected)
        meta, _ = packages.frontmatter(selected[packages.ENTRY])
        slug = prefix.rstrip("/").split("/")[-1] if prefix else meta["name"]
        if not packages.standard_slug(slug) or slug != meta["name"]:
            raise Problem(
                f"请让目录名和 SKILL.md 的 name 一致。{slug} 需使用小写字母、数字和单个连字符。"
            )
        method = packages.parse(selected[packages.ENTRY])
        packages.invocation(selected)
        identifier = skill_home.normalized(slug)
        if identifier in seen:
            raise Problem("包内有重复技能名，请分开导入。")
        seen.add(identifier)
        result[slug] = packages.Package(slug, selected, method)
    return result, ignored


def submit(paths, request):
    found, ignored = bundles(request)
    if not request.selected:
        with transaction(paths.database, write=False) as db:
            reviews = []
            for bundle in found.values():
                try:
                    reviews.append(skill_home.inspect_package(db, bundle))
                except Problem as exc:
                    reviews.append({"slug": bundle.slug, "name": bundle.method.name, "error": str(exc)})
        return {"items": reviews, "ignored": ignored}
    if len({s.slug for s in request.selected}) != len(request.selected):
        raise Problem("同一项技能只能选择一次。")
    saved = []
    with transaction(paths.database) as db:
        for item in request.selected:
            bundle = found.get(item.slug)
            if bundle is None:
                raise Problem("所选技能已变化，请重新预览。")
            row = skill_home.inspect_package(
                db, bundle, checksum=item.checksum, previous=item.previous, save=True
            )
            saved.append({**row, "slug": bundle.slug})
    if paths.desktop:
        for row in saved:
            bundle = found[row["slug"]]
            try:
                dest = paths.skills / bundle.slug
                if dest.exists():
                    row["working"] = "kept"
                    if packages.load(dest).checksum == bundle.checksum:
                        row["working"] = "same"
                else:
                    packages.write_new(paths, bundle.slug, bundle.files)
                    row["working"] = "created"
            except (OSError, Problem):
                row.setdefault("working", "unavailable")
    return {"saved": saved}


def export(path, key):
    with transaction(path, write=False) as db:
        skill, files = resources.skill_snapshot(db, key)
    if not files:
        raise Problem("导出 ZIP 需要完整的技能目录。")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as writer:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(skill["slug"] + "/" + name)
            writer.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()
