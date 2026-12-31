"""Immutable uploads and the only runtime-facing material reader."""

import hashlib
import io
import json
import re
import time
from pathlib import Path

from . import office_text
from .db import Problem, WriteTarget, event, new_id, now, one, rows, transaction, write_scope

MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
TEXT_FORMATS = {
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".tex",
    ".log",
    ".py",
    ".r",
    ".jl",
    ".sql",
    ".js",
    ".ts",
    ".toml",
    ".bib",
    ".ris",
}
DOCUMENT_FORMATS = {".pdf"} | office_text.FORMATS
INPUT_FORMATS = TEXT_FORMATS | DOCUMENT_FORMATS
OUTPUT_FORMATS = INPUT_FORMATS | {".png", ".jpg", ".jpeg", ".webp", ".svg"}
CHUNK = 16000


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(name: str):
    # Check Windows filenames on every platform, including alternate streams and devices.
    return bool(
        0 < len(name) <= 110
        and name == name.strip(" .")
        and not re.search(r'[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', name)
        and not re.fullmatch(
            r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])",
            name.split(".")[0].strip(),
            re.I,
        )
    )


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise Problem("请使用未加密的合成 PDF。", 422)
        if len(reader.pages) > 150:
            raise Problem("PDF 最多 150 页，请拆分后导入。", 413)
        parts, count = [], 0
        for i, page in enumerate(reader.pages, 1):
            text = page.extract_text().strip()
            count += len(text)
            if count > MAX_TEXT:
                raise Problem("PDF 文本过长，请拆分后导入。", 413)
            if text:
                parts.append(f"〔第 {i} 页〕\n{text}")
    except Problem:
        raise
    except Exception as exc:
        raise Problem("无法解析这份 PDF，请检查文件或改用 UTF-8 文本。", 422) from exc
    if not parts:
        raise Problem("没有提取到文字。扫描件请先转为可搜索的 PDF 或文本。", 422)
    return "\n\n".join(parts)


def document_text(ext, data):
    if ext == ".pdf":
        return pdf_text(data)
    if ext in office_text.FORMATS:
        return office_text.extract(ext, data, MAX_TEXT)
    raise Problem("无法预览这种文件，请下载原件。", 415)


def index_material(db, key, name, text):
    seq = db.execute(
        "INSERT INTO indexed_materials(material_id,text_sha256) VALUES(?,?)",
        (key, digest(text.encode())),
    ).lastrowid
    db.execute(
        "INSERT INTO material_search(rowid,body) VALUES(?,?)",
        (seq, name.casefold() + "\n" + text.casefold()),
    )


def upload(path: WriteTarget, name: str, data: bytes):
    if not safe_name(name):
        raise Problem("请使用有效文件名，不含路径，最多 110 个字符。", 422)
    if len(data) > MAX_BYTES:
        raise Problem("每份材料最多 8 MiB。", 413)
    ext = Path(name).suffix.lower()
    if ext in DOCUMENT_FORMATS:
        text = document_text(ext, data)
    elif ext in TEXT_FORMATS:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise Problem("文本需使用 UTF-8 编码。", 422) from exc
        if "\x00" in text or not text.strip():
            raise Problem("请添加包含有效文字的文件。", 422)
        if len(text) > MAX_TEXT:
            raise Problem("文本最多 2097152 个字符，请拆分后导入。", 413)
    else:
        raise Problem("支持可提取文字的 PDF、DOCX、XLSX、PPTX，以及 UTF-8 文本、表格和代码。", 415)
    checksum = digest(data)
    with write_scope(path) as db:
        key = new_id()
        if db.execute(
            "INSERT INTO materials VALUES (?,?,?,?,?,?,?) ON CONFLICT(name,sha256) DO NOTHING",
            (key, name, checksum, len(data), data, text, now()),
        ).rowcount:
            index_material(db, key, name, text)
        return one(
            db,
            "SELECT id,name,size,sha256,created_at FROM materials WHERE name=? AND sha256=?",
            (name, checksum),
        )


def original(db, key: str):
    item = one(db, "SELECT * FROM materials WHERE id=?", (key,))
    if digest(item["data"]) != item["sha256"]:
        raise Problem("材料校验失败，已停止读取。请核对原件。")
    return item


def ticket_identity(db, ticket: str):
    row = db.execute(
        """
        SELECT t.id,t.chat_id,t.session_id,t.status,t.body,a.materials_json,s.member_json,e.native_tools FROM turns t
        JOIN turn_sessions s ON s.turn_id=t.id
        JOIN turn_engines e ON e.turn_id=t.id
        JOIN chats c ON c.id=t.chat_id AND c.session_id=t.session_id
        JOIN members m ON c.member_id=m.id AND m.disabled=0
        JOIN access_log a ON a.chat_id=c.id AND a.revision=t.revision AND a.session_id=t.session_id
        WHERE t.ticket_hash=? AND t.expires>? AND t.status IN ('preparing','sending','running')
        """,
        (digest(ticket.encode()), int(time.time())),
    ).fetchone()
    if not row:
        raise Problem("本轮访问已结束。", 403)
    return row


def read_material(path: Path, ticket: str, args: dict):
    with transaction(path) as db:
        actor = ticket_identity(db, ticket)
        key = args.get("id")
        offset = args.get("offset", 0)
        length = args.get("length", CHUNK)
        if (
            actor["status"] == "preparing"
            or set(args) - {"id", "offset", "length"}
            or type(offset) is not int
            or not 0 <= offset <= MAX_TEXT + 10000
            or type(length) is not int
            or not 1 <= length <= MAX_TEXT + 10000
            or not isinstance(key, str)
            or key not in json.loads(actor["materials_json"])
            or not db.execute(
                "SELECT 1 FROM grants WHERE chat_id=? AND material_id=?", (actor["chat_id"], key)
            ).fetchone()
        ):
            event(db, actor["id"], "denied", "已拒绝读取", "材料未获本轮授权或参数无效。")
            if actor["status"] == "preparing":
                return {"error": "本轮尚未发出。"}
            # A transposed opaque id is not evidence of a missing source.
            # Return only the intersection of this turn and current grants.
            authorized = rows(
                db,
                """
                SELECT m.id,m.name FROM materials m JOIN grants g ON g.material_id=m.id
                WHERE g.chat_id=? AND m.id IN (SELECT value FROM json_each(?))
                AND m.id NOT IN (SELECT value FROM json_each(?,'$.library')) ORDER BY m.name,m.id""",
                (actor["chat_id"], actor["materials_json"], actor["member_json"]),
            )
            return {
                "error": "请从 authorized 复制完整的 32 位 id。offset 为非负整数，length 为正整数。"
                "参数错误不能判定材料缺失。"
                + (
                    "资料集版本请先用 search_library 查找。"
                    if json.loads(actor["member_json"]).get("library")
                    else ""
                ),
                "authorized": authorized,
            }
        try:
            item = original(db, key)
        except Problem:
            event(db, actor["id"], "denied", "材料校验失败", material_id=key)
            return {"error": "原件已无法核对。"}
        text = item["extracted"]
        chunk = text[offset : offset + min(length, CHUNK)]
        end = offset + len(chunk)
        detail = f"第 {offset + 1}–{end} 个字符，共 {len(text)} 个字符" if chunk else "已到文末"
        event(db, actor["id"], "read", "读取 " + item["name"], detail, key)
        return {
            "id": key,
            "name": item["name"],
            "sha256": item["sha256"],
            "text": chunk,
            "offset": offset,
            "nextOffset": end if end < len(text) else None,
        }
