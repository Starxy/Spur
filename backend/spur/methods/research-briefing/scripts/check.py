"""Check literal constraints against local drafts without modifying their bytes."""

import hashlib
import json
from pathlib import Path


def inspect(folder, item):
    name = item["name"]
    if (
        not name
        or name.startswith(".")
        or name != name.strip(" .")
        or any(c in name for c in "/\\:")
        or name.casefold() == "checks.json"
        or set(item) - {"name", "must", "avoid", "max_chars", "max_lines"}
    ):
        raise ValueError("请检查清单文件名和字段")
    file = folder / name
    if (
        file.is_symlink()
        or not file.is_file()
        or file.resolve().parent != folder.resolve()
        or file.stat().st_nlink != 1
        or file.stat().st_size > 2000000
    ):
        return {"name": name, "issues": ["文件缺失或无法核对"]}
    raw = file.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if "\0" in text:
        raise ValueError("请使用文本文件")
    counts = {"chars": len(text), "lines": len(text.splitlines())}
    issues = [] if text.strip() else ["文件为空"]
    for key, count in counts.items():
        limit = item.get("max_" + key)
        if limit is not None:
            if type(limit) is not int or limit < 0:
                raise ValueError("限制须为非负整数")
            if count > limit:
                issues.append(f"{key} 超过 {limit}")
    for key in ("must", "avoid"):
        terms = item.get(key, [])
        if not isinstance(terms, list) or not all(isinstance(t, str) and t for t in terms):
            raise ValueError("词表需要非空字符串")
        for term in terms:
            if (term in text) != (key == "must"):
                issues.append(("缺少 " if key == "must" else "含有 ") + term)
    return {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), **counts, "issues": issues}


if __name__ == "__main__":
    try:
        root = Path("outputs")
        items = json.loads((root / "checks.json").read_text("utf-8-sig"))["files"]
        if (
            not isinstance(items, list)
            or not 1 <= len(items) <= 32
            or len({i["name"].casefold() for i in items}) != len(items)
        ):
            raise ValueError("请提供 1 至 32 个不同的交付文件")
        files = [inspect(root, item) for item in items]
        print(
            json.dumps(
                {"passed": not any(r["issues"] for r in files), "files": files}, ensure_ascii=False
            )
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SystemExit(f"无法检查，请核对 checks.json。{exc}") from None
