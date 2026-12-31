"""Bounded Agent Skills bundles. Discovery never executes files."""

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from pydantic import ValidationError

from .db import Problem, encode
from .materials import DOCUMENT_FORMATS, TEXT_FORMATS, digest, document_text, safe_name
from .models import Skill
from .workspace import regular

ENTRY = "SKILL.md"
AGENTS = "agents/openai.yaml"
FOLDERS = {"assets", "references", "scripts", "agents", "core", "journal-formats", "tests"}
ROOT_FILES = {
    ENTRY,
    "LICENSE",
    "LICENSE.txt",
    "LICENSE.md",
    "NOTICE",
    "NOTICE.txt",
    "manifest.yaml",
    "README.md",
    "README_EN.md",
    "CHANGELOG.md",
}
FORMATS = TEXT_FORMATS | {
    ".sh",
    ".ps1",
    ".rst",
    ".xml",
    ".ini",
    ".css",
    ".html",
    ".mjs",
    ".cjs",
    ".tsx",
    ".jsx",
}
BINARY = DOCUMENT_FORMATS | {".png", ".jpg", ".jpeg", ".webp"}
MAX_FILES = 64
MAX_FILE = 256 * 1024
MAX_BINARY = 4 * 1024 * 1024
MAX_TOTAL = 6 * 1024 * 1024


def standard_slug(name):
    return bool(
        valid_slug(name)
        and "_" not in name
        and "--" not in name
        and not name.startswith("-")
        and not name.endswith("-")
        and name == name.lower()
    )


def valid_slug(value):
    return isinstance(value, str) and safe_name(value) and re.fullmatch(r"[\w-]{1,64}", value)


def sibling_names(body):
    """Only local links to sibling entry points. Never resolve a filesystem path."""
    matches = re.findall(r"\]\(\.\./([\w-]{1,64})/SKILL\.md(?:#[^\s()]*)?\)", body)
    return list(dict.fromkeys(s for s in matches if standard_slug(s)))


def valid_name(name: str):
    if not isinstance(name, str):
        return False
    if name in ROOT_FILES or name == AGENTS:
        return True
    parts = name.split("/")
    return (
        len(name) <= 160
        and 2 <= len(parts) <= 5
        and parts[0] in FOLDERS - {"agents"}
        and (parts[0] not in {"core", "journal-formats", "tests"} or name.endswith((".md", ".py")))
        and all(safe_name(p) for p in parts)
        and (
            Path(name).suffix.lower() in FORMATS
            # Codex icons are passive source files. Never embed the SVG in the UI.
            or (parts[0] == "assets" and Path(name).suffix.lower() == ".svg")
            or (parts[0] in {"references", "assets"} and Path(name).suffix.lower() in BINARY)
        )
        and parts[-1].lower() != "skill.md"
    )


def check_directory(path: Path):
    if (
        not path.is_absolute()
        or path.drive.startswith("\\\\")
        or path.is_symlink()
        or path.is_junction()
        or path.resolve() != path
        or not path.is_dir()
    ):
        raise Problem("请选择本机独立目录，不能使用共享路径、符号链接或联接点。")


def home(paths, *, create=False):
    root = paths.skills
    if root.absolute() != root.resolve() or root.drive.startswith("\\\\"):
        raise Problem("技能目录不能经过链接或共享路径。")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.exists():
        check_directory(root)
    return root


def read_bytes(file: Path, limit=MAX_FILE):
    if not regular(file):
        raise Problem("文件不是独立的普通文件或经过链接。")
    initial = file.stat()
    if initial.st_size > limit:
        raise Problem("文件超出大小限制。")
    with file.open("rb") as source:
        data = source.read(limit + 1)
        opened = os.fstat(source.fileno())
    if (
        len(data) != initial.st_size
        or not os.path.samestat(initial, opened)
        or opened.st_mtime_ns != initial.st_mtime_ns
        or not regular(file)
    ):
        raise Problem("文件正在变化，请稍后重试。")
    return data


def text(data: bytes):
    try:
        value = data.decode("utf-8-sig")
    except UnicodeError:
        raise Problem("文件需要使用 UTF-8 编码。") from None
    if "\0" in value:
        raise Problem("请使用纯文本文件。")
    return value


def contents(name, data):
    suffix = Path(name).suffix.lower()
    if suffix in DOCUMENT_FORMATS:
        return document_text(suffix, data)
    if suffix in BINARY:
        raise Problem("这是二进制资源。可用技能脚本按相对路径读取，或导出原包查看。")
    return text(data)


def preview(name, data):
    try:
        value = contents(name, data)
        if len(value) > MAX_FILE:
            return value[:MAX_FILE] + "\n〔长文件仅预览前 256 Ki 个字符〕"
        return value
    except Problem as exc:
        if Path(name).suffix.lower() in BINARY:
            return str(exc)
        raise


def validate_data(name, data):
    suffix = Path(name).suffix.lower()
    if len(data) > (MAX_BINARY if suffix in BINARY else MAX_FILE):
        raise Problem("文件超出大小限制。文本最多 256 KiB，二进制资源最多 4 MiB。")
    if suffix not in BINARY:
        text(data)
    elif suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise Problem("文件头与 PDF 不符。")


class Metadata(yaml.BaseLoader):
    """No type coercion, object constructors, aliases or ambiguous duplicate keys."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise Problem("SKILL.md 的元数据不支持 YAML 引用。")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep=deep)
        if len(result) != len(node.value):
            raise Problem("SKILL.md 元数据有重复字段。")
        return result


def frontmatter(data: bytes):
    source = text(data).replace("\r\n", "\n").replace("\r", "\n")
    matched = re.match(r"^---[ \t]*\n(.{1,8192}?)\n---[ \t]*\n(.*)$", source, re.S)
    if not matched:
        raise Problem("SKILL.md 开头需要用 --- 包围的 YAML 名称和说明，之后填写方法正文。")
    try:
        meta = yaml.load(matched[1], Loader=Metadata)
    except (yaml.YAMLError, RecursionError, TypeError, ValueError):
        raise Problem("无法读取 SKILL.md 的 YAML 元数据，请检查格式。") from None
    if not isinstance(meta, dict) or not all(
        isinstance(meta.get(k), str) for k in ("name", "description")
    ):
        raise Problem("请在 SKILL.md 开头填写 name 和 description。")
    return meta, matched[2]


def parse(data: bytes) -> Skill:
    meta, body = frontmatter(data)
    display = meta.get("metadata")
    title = display.get("display-name") if isinstance(display, dict) else None
    if not meta["name"].strip() or len(meta["name"]) > 64:
        raise Problem("技能 name 需要 1 至 64 个字符。")
    try:
        return Skill(
            name=title or meta["name"],
            description=" ".join(meta["description"].split()),
            body=body,
        )
    except ValidationError:
        raise Problem("请核对技能名称、适用场景和正文，最多分别为 64、1024 和 24000 个字符。") from None


def invocation(files):
    if AGENTS not in files:
        return {}
    data = files[AGENTS]
    if len(data) > 32768:
        raise Problem("agents/openai.yaml 不能超过 32 KiB。")
    try:
        doc = yaml.load(text(data), Loader=Metadata)
        interface = doc.get("interface", {})
        implicit = doc.get("policy", {}).get("allow_implicit_invocation", "true").lower()
        if implicit not in ("true", "false"):
            raise ValueError
        result = {"explicit_only": implicit == "false"}
        for key in ("display_name", "short_description", "default_prompt"):
            value = interface.get(key)
            if isinstance(value, str) and value.strip():
                result[key] = value.strip()[:500]
        return result
    except (yaml.YAMLError, RecursionError, TypeError, ValueError, AttributeError, Problem):
        raise Problem("请核对 agents/openai.yaml 的界面和调用策略。") from None


@dataclass(frozen=True)
class Package:
    slug: str
    files: dict[str, bytes]
    method: Skill
    ignored: int = 0

    @property
    def manifest(self):
        return [
            {"path": name, "size": len(data), "sha256": digest(data)}
            for name, data in sorted(self.files.items())
        ]

    @property
    def checksum(self):
        return digest(encode([self.slug, self.manifest]).encode())

    @property
    def notes(self):
        meta, _ = frontmatter(self.files[ENTRY])
        notes = []
        if not standard_slug(meta["name"]) or self.slug != meta["name"]:
            notes.append(
                "该技能使用本机名称。标准 name 需与目录名相同，使用小写字母、数字和单个连字符。"
            )
        if "allowed-tools" in meta or AGENTS in self.files:
            notes.append("保留元数据。工具声明和外部依赖不会自动授权或安装。")
        siblings = sibling_names(self.method.body)
        if siblings:
            names = "、".join("$" + slug for slug in siblings[:24])
            notes.append(
                f"文中还引用了 {names}" + (" 等" if len(siblings) > 24 else "") + "，请核对授权版本。"
            )
        return notes


def load(folder: Path):
    check_directory(folder)
    if not valid_slug(folder.name):
        raise Problem("技能目录名限 1 至 64 个文字、数字、连字符或下划线。")
    files, seen = {}, set()
    pending = [folder]
    total = visited = ignored = 0
    while pending:
        here = pending.pop()
        check_directory(here)
        with os.scandir(here) as entries:
            for entry in entries:
                visited += 1
                if visited > 256:
                    raise Problem("技能目录条目过多，请精简后重试。")
                file = Path(entry.path)
                name = file.relative_to(folder).as_posix()
                if entry.name.startswith(".") or entry.name == "__pycache__":
                    ignored += 1
                    continue
                if here == folder and name not in ROOT_FILES | FOLDERS:
                    ignored += 1
                    continue
                if file.is_symlink() or file.is_junction():
                    raise Problem("技能包中不能包含符号链接或联接点。")
                if entry.is_dir(follow_symlinks=False):
                    if name == ENTRY or len(name.split("/")) > 4 or not safe_name(entry.name):
                        raise Problem("请检查技能子目录名称或层数。")
                    pending.append(file)
                    continue
                normalized = unicodedata.normalize("NFKC", name).casefold()
                if normalized in seen or not valid_name(name):
                    raise Problem(f"不支持或重复的技能文件名：{name[:160]}。")
                if len(files) >= MAX_FILES:
                    raise Problem("每包最多 64 份文件。")
                try:
                    data = read_bytes(file, MAX_BINARY if file.suffix.lower() in BINARY else MAX_FILE)
                    validate_data(name, data)
                except Problem as exc:
                    raise Problem(f"{name}：{exc}") from None
                total += len(data)
                if total > MAX_TOTAL:
                    raise Problem("技能包总大小不能超过 6 MiB。")
                files[name] = data
                seen.add(normalized)
    if ENTRY not in files:
        raise Problem("缺少 SKILL.md。")
    invocation(files)
    return Package(folder.name, files, parse(files[ENTRY]), ignored)


def write_new(paths, slug, files):
    """Publish a complete new folder. Never replace an existing working copy."""
    if not valid_slug(slug) or any(not valid_name(name) for name in files):
        raise Problem("请检查技能目录名或文件名。")
    root = home(paths, create=True)
    dest = root / slug

    def check_destination():
        if dest.exists() or dest.is_symlink() or dest.is_junction():
            raise Problem("此技能目录已存在，请检查工作副本，不会覆盖原文件。")

    check_destination()
    with TemporaryDirectory(dir=root, prefix=".preparing-") as temp:
        staging = Path(temp) / slug
        for name, data in files.items():
            file = staging / name
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with file.open("xb") as stream:
                stream.write(data)
        result = load(staging)
        # On Windows an open handle to a newly written file can briefly
        # prevent renaming its directory. Never replace a competing copy.
        for delay in (0.03, 0.10, 0.25, None):
            try:
                staging.rename(dest)
                break
            except PermissionError as exc:
                if delay is None or getattr(exc, "winerror", None) not in (5, 32):
                    raise
                time.sleep(delay)
                check_destination()
    return result
