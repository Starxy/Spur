"""Executed only inside the disposable analysis image, never by the API or worker."""

import base64
import contextlib
import io
import json
import os
import sys
import traceback
from collections.abc import ItemsView, ValuesView
from pathlib import Path


def restore(root, previous, references):
    root.mkdir()
    versions = set(references) | {key.split("/")[0] for key in previous}
    for version in versions:
        if not (version.startswith("E") and version[1:].isdigit()):
            raise ValueError("无效的文件版本。")
        (root / version).mkdir()
    for key, text in previous.items():
        (root / key).write_text(text, encoding="utf-8")
    return versions


class Inputs(dict):
    """Report ordinary reads through the notebook interfaces, not just the inputs offered."""

    def __init__(self, values, used):
        super().__init__(values)
        self.used = used

    def __getitem__(self, key):
        value = super().__getitem__(key)
        self.used.add(key)
        return value

    def get(self, key, default=None):
        return self[key] if key in self else default

    def values(self):
        return ValuesView(self)

    def items(self):
        return ItemsView(self)

    def copy(self):
        self.used.update(self)
        return super().copy()


def execute(task, root, previous, tables, scope):
    # Only the user program runs inside this observation window. Exclude input
    # preparation, figure collection, and the subsequent scan for output files.
    sources, artifacts = set(), set()
    paths = {os.path.abspath(prefix + k): (sources, k) for k in task["files"] for prefix in ("", "files/")}
    paths.update({str(root / k): (artifacts, k) for k in previous})

    def observe(event, args):
        if event != "open" or not paths:
            return
        name, _, flags = args
        if not isinstance(name, (str, bytes)) or flags & os.O_WRONLY:
            return
        if entry := paths.get(os.path.abspath(os.fsdecode(name))):
            entry[0].add(entry[1])

    scope.update(files=Inputs(task["files"], sources), tables=Inputs(tables, sources),
                 workspace=Inputs(previous, artifacts))
    sys.addaudithook(observe)
    try:
        exec(compile(task["code"], "analysis.py", "exec"), scope)
    finally:
        paths.clear()
    return {"sources": sorted(sources.intersection(task["files"])), "files": sorted(artifacts.intersection(previous))}


def changes(root, previous, versions, result):
    # No directory is mounted. Publish changed text only, under this call's own ID.
    outputs = {}
    for folder in [root, *(root / version for version in sorted(versions))]:
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("请保留工作目录，结果只支持普通文件。")
        for path in sorted(folder.iterdir()):
            if folder == root and path.name in versions:
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError("请在 workspace 中保存普通文件，不支持链接和子目录。")
            if path.suffix.lower() == ".png":
                if "image" in result:
                    result["warning"] = "每次只返回一张图。请分次保存其余图表。"
                elif path.stat().st_size > 196608:
                    result["warning"] = "PNG 大于 192 KiB，未收录该图。请缩小画布。"
                else:
                    from PIL import Image
                    try:
                        with Image.open(path, formats=["PNG"]) as image:
                            if max(image.size) > 3000:
                                raise ValueError
                            image.verify()
                        result["image"] = base64.b64encode(path.read_bytes()).decode()
                    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                        result["warning"] = "未收录无效或尺寸过大的 PNG。"
                continue
            if path.stat().st_size > 32768:
                raise ValueError("分析文件超过 32 KiB，请缩小范围。")
            text = path.read_bytes().decode("utf-8")
            if previous.get(path.relative_to(root).as_posix()) == text:
                continue
            if path.name in outputs:
                raise ValueError("本次生成了同名文件，请用不同文件名。")
            outputs[path.name] = text
            if len(outputs) > 4:
                raise ValueError("每次最多保存 4 份分析文件。")
    return outputs


def main():
    import pandas as pd

    task = json.load(sys.stdin)
    root = Path.cwd() / "workspace"
    previous = task["workspace"]

    def save(name, value):
        if isinstance(value, (pd.DataFrame, pd.Series)):
            value = value.to_csv(index=False)
        if not isinstance(name, str) or not isinstance(value, str):
            raise ValueError("save(name, data) 只接受文件名以及文本或 DataFrame。")
        path = Path(name)
        if not path.name or path.is_absolute() or ".." in path.parts:
            raise ValueError("请在工作目录内使用简单文件名。")
        if path.parts[0] == root.name:
            path = path.relative_to(root.name)
        if not path.name or (len(path.parts) > 1 and path.parent.as_posix() not in versions):
            raise ValueError("请用 save('结果.csv', data) 保存文件，版本号由工作区自动分配。")
        (root / path).write_text(value, encoding="utf-8")

    streams = io.StringIO()
    result = {}
    with contextlib.redirect_stdout(streams), contextlib.redirect_stderr(streams):
        try:
            if Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc").is_file():
                Path("matplotlibrc").write_text("font.sans-serif: WenQuanYi Zen Hei, DejaVu Sans\n", encoding="utf-8")
            # Synthetic IDs only. The current directory is a disposable tmpfs.
            versions = restore(root, previous, task.get("references", []))
            Path("files").mkdir()
            for name, text in task["files"].items():
                if not (name.startswith("M") and name[1:].isdigit()):
                    raise ValueError("Unknown material")
                Path(name).write_text(text, encoding="utf-8")
                Path("files", name).hardlink_to(name)
            tables = {name: pd.read_csv(io.StringIO(task["files"][name]), sep=sep, keep_default_na=False)
                      for name, sep in task["separators"].items()}
            result["access"] = execute(task, root, previous, tables, {"pd": pd, "__name__": "__main__", "save": save})
            result["outputs"] = changes(root, previous, versions, result)
            plt = sys.modules.get("matplotlib.pyplot")
            if "image" not in result and plt is not None and plt.get_fignums():
                buffer = io.BytesIO()
                plt.gcf().savefig(buffer, format="png", dpi=105)
                if buffer.tell() <= 196608:
                    result["image"] = base64.b64encode(buffer.getvalue()).decode()
                else:
                    result["warning"] = "图像大于 192 KiB，请缩小画布。"
        except Exception as exc:
            result["error"] = traceback.format_exc(limit=3)[-800:]
            if isinstance(exc, FileNotFoundError) or isinstance(exc, AttributeError) and exc.name == "read":
                result["error"] = (result["error"][-630:] +
                                   "输入文件路径为 files/材料编号，无扩展名。files[编号] 直接返回文本，"
                                   "workspace 只保存分析结果。")
    result["stdout"] = streams.getvalue()[:5000]
    result["truncated"] = streams.tell() > 5000
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
