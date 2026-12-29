"""Make a portable Windows ZIP from the generated release, not from the repository."""

import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

desktop = Path(__file__).resolve().parent
version = json.loads((desktop / "package.json").read_bytes())["version"]
release = desktop / "release"
app = release / version / "Spur-win32-x64"
stamp = json.loads((app / "Spur-build.json").read_bytes())
if stamp != {"name": "spur-desktop", "version": version} or not (app / "Spur.exe").is_file():
    raise SystemExit("请先构建 Windows 桌面包。")
archive = release / f"Spur-{stamp['version']}-win-x64.zip"
with tempfile.TemporaryDirectory(dir=release) as temp:
    output = Path(temp) / archive.name
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for item in sorted(app.rglob("*")):
            if item.is_symlink() or item.is_junction() or item.resolve() != item:
                raise SystemExit("桌面包出现外部链接，请重新构建。")
            if not item.is_file():
                continue
            if item.suffix.lower() in {".pyc", ".sqlite", ".sqlite3", ".db", ".log", ".key", ".pem"}:
                raise SystemExit(f"桌面包出现非发布文件 {item.name}，请重新构建。")
            bundle.write(item, item.relative_to(app.parent).as_posix())
    with zipfile.ZipFile(output) as bundle:
        bad = bundle.testzip()
        if bad:
            raise SystemExit(f"校验失败 {bad}")
    with output.open("rb") as source:
        sha256 = hashlib.file_digest(source, "sha256").hexdigest()
    output.replace(archive)
    archive.with_suffix(".zip.sha256").write_text(f"{sha256}  {archive.name}\n", encoding="ascii")
print(archive, archive.stat().st_size, sha256)
