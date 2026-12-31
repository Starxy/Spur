"""Bounded, line-numbered comparison of two selected text originals."""

import difflib
import hashlib
import json
import re
from pathlib import Path


def plain(path):
    return re.sub(r"^[a-f0-9]{32}_", "", path.name)


def main():
    out = Path("outputs")
    out.mkdir(exist_ok=True)
    options = out / "versions.json"
    files = sorted(
        (
            p
            for p in Path("inputs").iterdir()
            if p.is_file() and p.suffix.lower() in {".md", ".txt", ".csv", ".tsv", ".tex", ".rst"}
        ),
        key=plain,
    )
    if options.exists():
        config = json.loads(options.read_text("utf-8-sig"))
        order = []
        for role in ("before", "after"):
            matches = [f for f in files if config[role] in (plain(f), f.name)]
            if len(matches) != 1:
                raise ValueError(f"{role} 没有唯一的输入版本")
            order.extend(matches)
        files = order
    elif len(files) != 2 or plain(files[0]) == plain(files[1]):
        raise ValueError("请在 outputs/versions.json 中指定两个版本")
    if files[0] == files[1]:
        raise ValueError("请选择不同的输入版本")
    raw = [f.read_bytes() for f in files]
    lines = [b.decode("utf-8-sig").splitlines() for b in raw]
    if sum(map(len, raw)) > 1_500_000 or max(map(len, lines)) > 6000:
        raise ValueError("文本过长，请按章节比对")
    diff = list(difflib.unified_diff(*lines, *(f.name for f in files), n=2, lineterm=""))
    (out / "revisions.txt").write_text("\n".join(diff), encoding="utf-8", newline="\n")
    print(
        json.dumps(
            {
                "sources": [
                    {"file": f.name, "sha256": hashlib.sha256(b).hexdigest()}
                    for f, b in zip(files, raw, strict=True)
                ],
                "identical_bytes": raw[0] == raw[1],
                "identical_lines": lines[0] == lines[1],
                "blocks": sum(s.startswith("@@ ") for s in diff),
                "preview": "\n".join(diff)[:2500],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"无法比对。{exc}") from None
