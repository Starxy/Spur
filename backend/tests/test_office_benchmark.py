import json

import pytest

from benchmark.office_cases import CASES
from benchmark.office_grade import CSV, EXPECTED, JSON, grade, table
from benchmark.single import setup
from spur.config import Paths

NOTICE = "时间 2027-06-02 14:30\n地点 B305\n准备 蓝色样册和修订清单\n"
GOLD = {
    **{k: v.encode("utf-8-sig") for k, v in CSV.items()},
    **{k: json.dumps(v).encode() for k, v in JSON.items()},
    "notice.md": NOTICE.encode(),
}


@pytest.mark.parametrize("case", CASES)
def test_real_upload_and_all_required_deliveries(tmp_path, case):
    task = CASES[case]
    job = setup(Paths(tmp_path, tmp_path / "test"), "agy", "spur", task.ask, task.files)
    assert len(job.materials) == len(task.files)
    names = EXPECTED[case]
    reply = "\n".join(names)
    if case == "versions":
        reply += " 修改 2、新增 1、删除 1。"
    files = {name: GOLD[name] for name in names}
    assert grade(case, reply, files)["pass"]
    assert not grade(case, "", files)["pass"]
    for name in names:
        invalid = {**files, name: b"\xff"}
        assert not grade(case, reply, invalid)["pass"]
        assert not grade(case, reply, {n: raw for n, raw in files.items() if n != name})["pass"]


def test_type_errors_not_masked_by_python_equality_or_json_duplicate_keys():
    case = "deadline"
    reply = "timeline.csv delivery.json"
    old = GOLD["delivery.json"]
    for broken in (old.replace(b"false", b"0"), b'{"on_time":true,' + old[1:]):
        assert not grade(case, reply, {**GOLD, "delivery.json": broken})["pass"]


def test_rounding_and_sorting_and_old_information():
    rows = table(CSV["totals.csv"])
    assert rows[-1][-2:] == ["-0.01", "-0.01"]
    assert rows[2][-2:] == ["", ""]
    changed = CSV["totals.csv"].replace("9.01", "9.00").encode()
    score = grade("totals", "totals.csv issues.csv", {**GOLD, "totals.csv": changed})
    assert not score["files_pass"] and "第 2 行" in score["issues"]["totals.csv"]
    stale = NOTICE.replace("B305", "B305 (曾为 A201)").encode()
    assert not grade("handoff", "notice.md\ntodo.csv", {**GOLD, "notice.md": stale})["pass"]
