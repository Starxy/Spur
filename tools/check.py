"""Verify the imported research baseline and rerun both offline reference suites."""

import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs" / "baseline"
REFS = ROOT / "references"
KITS = {
    "research-demo": "科研智能体架构验证包.zip",
    "research-planner": "自主科研规划参考实现.zip",
}


def check_hash(data, expected, label):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"文件校验不一致：{label}")


def check_baseline():
    lines = (BASELINE / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    for line in lines:
        digest, name = line.split("  ", 1)
        check_hash((BASELINE / name).read_bytes(), digest, name)
    print(f"正式资料 {len(lines)} 份，校验通过。")
    for kit, archive in KITS.items():
        with zipfile.ZipFile(BASELINE / archive) as z:
            for member in z.namelist():
                path = (REFS / member).resolve()
                if not path.is_relative_to(REFS / kit) or path.read_bytes() != z.read(member):
                    raise ValueError(f"参考文件与原包不一致：{member}")
            print(f"{kit} 的 {len(z.namelist())} 个文件与原包相同。")


def check_local_sources():
    archive = ROOT / "local" / "upstream" / "cited-files.zip"
    if not archive.is_file():
        print("未发现可选的本机源码快照，跳过此项。")
        return
    with (REFS / "upstream.tsv").open(encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f, delimiter="\t"))
    with zipfile.ZipFile(archive) as z:
        for row in records:
            member = f"{row['key']}/{row['file']}"
            check_hash(z.read(member), row["sha256"], member)
    print(f"本机的 {len(records)} 份引用文件均与版本清单匹配。")


def run(kit, *args):
    return subprocess.check_output(
        [sys.executable, "-E", "-s", "-S", "-B", "-X", "utf8", *args],
        cwd=REFS / kit,
        encoding="utf-8",
    )


def check_replays():
    result = json.loads(run("research-demo", "handoff.py"))
    if result["host_calls"] != 2 or result["after_replay"]:
        raise ValueError("交接后发生重复派工或重复提交")
    print("交接回放通过。两项任务调用两次，重放没有新增派工。")
    for case, trace in [("main", "recheck"), ("offset", "offset")]:
        report = json.loads(run("research-planner", "run.py", "--case", case, "--critic", "--json"))
        saved = REFS / "research-planner" / "traces" / f"{trace}.json"
        if report != json.loads(saved.read_text(encoding="utf-8")):
            raise ValueError(f"研究回放与存档不一致：{case}")
        last = report["events"][-1]
        detail = last["report"]["detail"]
        print(f"{case} 第 {last['round_no']} 轮，甲 {detail['甲']:g}，乙 {detail['乙']:g}。")


def main():
    check_baseline()
    check_local_sources()
    for kit in KITS:
        print(f"运行 {kit} 测试", flush=True)
        run(kit, "-m", "unittest", "discover", "-q")
    check_replays()


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        sys.exit(f"检查失败：{exc}")
