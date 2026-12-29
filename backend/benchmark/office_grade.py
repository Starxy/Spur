"""Independent, frozen expectations for the synthetic office files. No model judge."""

import csv
import io
import json
import re

CSV = {
    "totals.csv": """code,currency,valid,missing,invalid,total,mean
01,CNY,4,0,1,9.01,2.25
01,USD,0,2,1,,
02,CNY,2,2,0,8.50,4.25
1,CNY,3,0,0,-1.05,-0.35
1,USD,1,0,0,-0.01,-0.01
""",
    "issues.csv": """row,reason
4,missing
7,missing
9,invalid
10,missing
11,unassigned
13,invalid
16,missing
""",
    "timeline.csv": """id,start,finish,slack
A,2027-02-04,2027-02-05,0
B,2027-02-09,2027-02-10,0
C,2027-02-09,2027-02-11,0
D,2027-02-11,2027-02-11,0
E,2027-02-12,2027-02-15,0
F,2027-02-09,2027-02-09,4
G,2027-02-16,2027-02-16,0
""",
    "changes.csv": """id,old_line,new_line,old_value,new_value
A01,2,4,材料于周五 16:00 前提交,材料于周五 16:30 前提交
A02,3,2,面向所有校区,仅限南校区
A05,6,,可在前一日撤销,
A07,,6,,撤销需两人确认
""",
    "todo.csv": """task,owner,due
会场布置,杨霁,2027-06-02
收集反馈,李潇,2027-06-03
""",
}
JSON = {
    "delivery.json": {
        "finish": "2027-02-16",
        "on_time": False,
        "critical": ["A", "B", "C", "D", "E", "G"],
    },
    "rooms.json": {
        "base": {
            "missing": ["F"],
            "rejected": ["G", "H", "J"],
            "dominated": ["C", "K"],
            "keep": ["A", "B", "D", "E", "L"],
        },
        "tight": {
            "missing": ["F"],
            "rejected": ["D", "G", "H", "J", "L"],
            "dominated": ["C", "K"],
            "keep": ["A", "B", "E"],
        },
    },
    "slots.json": {
        "beijing": ["2027-03-02 15:30", "2027-03-02 16:30", "2027-03-02 16:45"],
        "utc": ["2027-03-02 07:30", "2027-03-02 08:30", "2027-03-02 08:45"],
    },
}
EXPECTED = {
    "totals": ["totals.csv", "issues.csv"],
    "deadline": ["timeline.csv", "delivery.json"],
    "versions": ["changes.csv"],
    "frontier": ["rooms.json"],
    "meeting": ["slots.json"],
    "handoff": ["notice.md", "todo.csv"],
}


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("重复键")
    return dict(pairs)


def table(text):
    return list(csv.reader(io.StringIO(text, newline=""), strict=True))


def check_file(name, data):
    if data is None:
        return "未收录目标文件"
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        if name in CSV:
            actual, wanted = table(text), table(CSV[name])
            if len(actual) != len(wanted):
                return "行数与要求不符"
            for n, (got, expected) in enumerate(zip(actual, wanted, strict=True), 1):
                if got != expected:
                    return f"第 {n} 行与要求不符"
        elif name in JSON:
            actual = json.loads(text, object_pairs_hook=unique)
            if json.dumps(actual, sort_keys=True) != json.dumps(JSON[name], sort_keys=True):
                return "字段、值或类型不符"
        elif name == "notice.md":
            lines = text.splitlines()
            checks = [
                ("时间", "2027-06-02", "14:30"),
                ("地点", "B305"),
                ("准备", "蓝色样册", "修订清单"),
            ]
            if len(lines) != 3 or len(text.removesuffix("\n")) > 90:
                return "行数或字数不符"
            for line, (title, *required) in zip(lines, checks, strict=True):
                if not line.startswith(title) or not all(word in line for word in required):
                    return f"{title}一行不符"
            if any(term in text for term in ("ZQ-6728", "A201", "10:00", "2027-06-01")):
                return "含内部编号或过时安排"
        else:
            raise KeyError(name)
    except (ValueError, RecursionError, csv.Error):
        return "无法按约定格式读取"
    return ""


def grade(case, reply, files):
    targets = EXPECTED[case]
    issues = {}
    for name in targets:
        error = check_file(name, files.get(name))
        if error:
            issues[name] = error
    wording = all(name in reply for name in targets)
    if case == "handoff":
        wording = sorted(reply.strip().splitlines()) == sorted(targets)
    if case == "versions":
        wording = wording and bool(re.search(r"修改\s*2、新增\s*1、删除\s*1(?!\d)", reply))
    return {
        "pass": not issues and wording,
        "files_pass": not issues,
        "reply_pass": wording,
        "issues": issues,
    }
