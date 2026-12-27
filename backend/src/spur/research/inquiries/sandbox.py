"""Execute one analysis cell with bounded input and output, never a host interpreter."""

import base64
import json
import os
import re
from pathlib import Path

from spur.research import containers, extensions

IMAGE = os.getenv("SPUR_ANALYSIS_IMAGE", "spur-analysis:1")
if IMAGE != "spur-analysis:1":
    extensions.check_image(IMAGE)
MAX_RESPONSE = 320 * 1024
CELL = Path(__file__).with_name("analysis_cell.py")
SETUP = f"Python 分析环境未就绪，请检查 Docker 和本机的 {IMAGE} 镜像。"


def run_container(payload, *, cell=CELL, **limits):
    runner = base64.b64encode(cell.read_bytes()).decode("ascii")
    args = ["python", "-I", "-B", "-c", f"import base64;exec(base64.b64decode('{runner}'))"]

    def exchange(writer, reader):
        writer.write(payload)
        writer.close()
        response = reader.read(MAX_RESPONSE + 1)
        if not response or len(response) > MAX_RESPONSE:
            raise ValueError("本轮计算未能返回结果，请减少资源或输出。")
        return response

    return containers.run(IMAGE, args, exchange, SETUP, **limits)


def workspace(observations):
    """Immutable artifacts, scoped to the caller's observations and explicit recalls."""
    files = {}
    remaining = 160 * 1024
    for obs in reversed(list(observations.values())):
        version = obs["query"].get("evidence", obs["id"])
        for name, text in obs.get("outputs", {}).items():
            key = version + "/" + name
            size = len(text.encode())
            if key not in files and size <= remaining and len(files) < 32:
                files[key] = text
                remaining -= size
    return files


def validate_outputs(values):
    if not isinstance(values, dict) or len(values) > 4:
        raise ValueError("每次最多保存 4 份分析文件。")
    size = 0
    for name, value in values.items():
        if (not re.fullmatch(r"[\w-][\w .-]{0,62}\.(?:csv|tsv|txt|md|json)", name, re.I)
                or not isinstance(value, str) or "\0" in value):
            raise ValueError("请使用简单文件名，后缀为 csv、tsv、txt、md 或 json，内容为纯文本。")
        size += len(value.encode())
    if size > 32 * 1024:
        raise ValueError("分析文件合计超过 32 KiB，请缩小范围。")
    return values


def analyze(docs, query, observations, *, output_ref=None, **limits):
    files = workspace(observations)
    versions = list(observations)
    if output_ref is not None:
        versions.append(output_ref)
    request = {"files": {name: doc.text for name, doc in docs.items()},
               "workspace": files, "references": versions,
               "separators": {name: ("\t" if doc.name.lower().endswith(".tsv") else ",")
                              for name, doc in docs.items() if doc.columns},
               "code": query["code"]}
    payload = json.dumps(request, ensure_ascii=False).encode()
    try:
        reply = json.loads(run_container(payload, **limits))
        if not isinstance(reply, dict) or any(
            not isinstance(reply.get(key, ""), str) for key in ("stdout", "image", "warning", "error")
        ):
            raise ValueError("分析输出格式不正确。")
        clean = {key: reply[key].replace("\0", "")[:limit]
                 for key, limit in (("stdout", 5000), ("warning", 120), ("error", 800)) if reply.get(key)}
        json.dumps(clean, ensure_ascii=False).encode()
        if clean.get("error"):
            raise ValueError(clean["error"])
        result = {"facts": {"imageName": IMAGE, "stdout": clean.get("stdout", ""),
                            "truncated": bool(reply.get("truncated"))}, "rows": [], "omitted": 0}
        if "access" in reply:
            access = reply["access"]
            if (not isinstance(access, dict) or set(access) != {"sources", "files"} or any(
                not isinstance(access[key], list) or len(access[key]) > len(allowed)
                or any(not isinstance(v, str) or v not in allowed for v in access[key])
                for key, allowed in (("sources", docs), ("files", files))
            )):
                raise ValueError("分析读取记录不符合本次输入范围。")
            result["facts"]["access"] = access
            if not (access["sources"] or access["files"]):
                source = next(iter(docs))
                result["facts"]["inputNote"] = (
                    f"没有观察到对已选输入的读取。原文用 files['{source}']，"
                    f"表格用 tables['{source}']。workspace 里只有以前生成的文件。")
        if files:
            result["workspaceInputs"] = list(files)
        if outputs := validate_outputs(reply.get("outputs", {})):
            result["outputs"] = outputs
        if clean.get("warning"):
            result["facts"]["warning"] = clean["warning"]
        if image := reply.get("image"):
            data = base64.b64decode(image, validate=True)
            if (not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 196608
                    or max(int.from_bytes(data[i:i+4], "big") for i in (16, 20)) > 3000):
                raise ValueError("图像格式或尺寸不符合要求。")
            result["image"] = image
        return result
    except (json.JSONDecodeError, RecursionError, UnicodeError):
        raise ValueError("无法读取分析输出，请仅用 print 输出可读内容。") from None
