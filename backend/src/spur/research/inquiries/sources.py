"""Read only the versions bound to this order. CSV locations are physical lines."""

import csv
import io
from dataclasses import dataclass, field
from uuid import uuid4

from sqlalchemy import text

from spur.errors import Failure
from spur.materials import ArtifactStore, TextFile
from spur.research.inquiries import TEAM_PROTOCOL, Material


class MaterialError(ValueError):
    def __init__(self, position: int, line: int, message: str):
        self.detail = {"file": position, "line": line, "message": message}


@dataclass
class Document:
    code: str
    name: str
    text: str
    columns: list[str] = field(default_factory=list)
    rows: list[tuple[int, list[str]]] = field(default_factory=list)

    @property
    def lines(self):
        # CSV and the browser anchor rows at CR, LF or CRLF. Other Unicode
        # separators can be part of a cell and must not move later citations.
        return [
            line.removesuffix("\n") for line in io.StringIO(self.text.removeprefix("\ufeff"), newline=None)
        ]

    def metadata(self):
        return {
            "id": self.code, "name": self.name, "lines": len(self.lines),
            "columns": self.columns, "rows": len(self.rows) if self.columns else None,
        }


def parse(index: int, name: str, content: str) -> Document:
    doc = Document(f"M{index}", name, content)
    raw = content.removeprefix("\ufeff")
    if not raw.strip():
        raise MaterialError(index, 1, "文件里没有内容。")
    if not name.lower().endswith((".csv", ".tsv")):
        return doc
    delimiter = "\t" if name.lower().endswith(".tsv") else ","
    reader = csv.reader(io.StringIO(raw, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next(reader)
        if (not 1 <= len(header) <= 32 or len(set(header)) != len(header)
                or any(not c.strip() or len(c) > 64 or "\n" in c or "\r" in c for c in header)):
            raise MaterialError(index, 1, "首行请写 1 到 32 个不重复的列名，每个不超过 64 个字。")
        doc.columns = header
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise MaterialError(index, reader.line_num, f"这一行有 {len(row)} 列，表头有 {len(header)} 列。")
            if any("\n" in cell or "\r" in cell for cell in row):
                raise MaterialError(index, reader.line_num, "请把每条记录放在一行内。")
            doc.rows.append((reader.line_num, row))
    except csv.Error:
        raise MaterialError(index, reader.line_num, "请检查引号和列分隔符。") from None
    return doc


def load(session, member, run, *, analyze: bool):
    refs = session.execute(text("""
        SELECT rev FROM inquiry_source WHERE project_id=:project AND inquiry_id=:run
        ORDER BY position FOR SHARE
    """), {"project": run.project_id, "run": run.id}).scalars().all()
    files, authority = ArtifactStore(session, member).research_files(refs, analyze=analyze)
    order = run.mandate
    remote_only = order["protocol"] == TEAM_PROTOCOL and order["online"] and any(
        "literature" in allowed for allowed in order["scopes"].values()
    )
    if len(files) != len(order["sources"]) or not files and not remote_only:
        raise Failure("task_conflict")
    if analyze and (not member.can_analyze or authority != order["authority"]):
        raise Failure("forbidden")
    documents = {}
    for index, (file, meta) in enumerate(zip(files, order["sources"], strict=True), 1):
        if file.rev != meta["rev"] or file.source != meta["name"] or file.sha256 != meta["sha256"]:
            raise Failure("task_conflict")
        doc = parse(index, file.source, file.payload.decode())
        if any(value != meta.get(k) for k, value in doc.metadata().items()):
            raise Failure("task_conflict")
        documents[doc.code] = doc
    return documents


def register(session, member, cmd, previous):
    store = ArtifactStore(session, member)
    refs, sources = [], []
    names = set()
    old = {s["rev"]: s for s in previous.mandate["sources"]} if previous else {}
    total = 0
    for index, item in enumerate(cmd.materials, 1):
        if isinstance(item, Material):
            encoded = item.text.encode()
            if len(encoded) > 65536:
                raise MaterialError(index, 1, "每份材料最多 64 KiB。")
            doc = parse(index, item.name, item.text)
            upload = TextFile(kind="research", source=item.name, data=encoded)
            stored = store.register(upload.intent(uuid4().hex), upload)
            source = {**doc.metadata(), "rev": stored["rev"], "sha256": stored["sha256"],
                      "sizeBytes": stored["sizeBytes"]}
        elif item.rev in old:
            source = {**old[item.rev], "id": f"M{index}"}
        else:
            raise Failure("invalid_request")
        name = source["name"].strip().casefold()
        if name in names:
            raise MaterialError(index, 1, "材料同名，请换个名字。")
        names.add(name)
        total += source["sizeBytes"]
        if total > 262144:
            raise Failure("too_large")
        sources.append(source)
        refs.append(source["rev"])
    _, authority = store.research_files(refs, analyze=True)
    return sources, authority
