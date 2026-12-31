import json

import pytest

from spur.starters import package

from .test_method_scripts import execute, prepare


def test_compare_text_with_numbers_and_reordered_versions(paths):
    before = "范围\n原始两批\n成本 17 元"
    after = "范围\n仅剩一批\n成本 16 元\n"
    skill = prepare(paths, "revision", {"B.md": before, "A.md": after})
    (paths.root / "outputs/versions.json").write_text('{"before":"B.md","after":"A.md"}')
    result = execute(paths, skill / "scripts/compare.py")
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)
    assert info["blocks"] == 1
    diff = (paths.root / "outputs/revisions.txt").read_text("utf-8")
    assert "-成本 17 元" in diff and "+成本 16 元" in diff and info["preview"] == diff


def test_weekend_and_holiday_slack(paths):
    config = json.loads(package("reporting").files["assets/plan.json"])
    config["holidays"] = ["2027-01-05", "2027-01-06"]
    skill = prepare(paths, "reporting", {"plan.json": json.dumps(config)})
    result = execute(paths, skill / "scripts/schedule.py")
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)
    assert info["working_days"] == 4 and info["finish"] == "2027-01-11" and not info["on_time"]
    assert info["tasks"]["校稿"]["slack"] == 1 and info["tasks"]["绘图"]["slack"] == 0
    assert info["tasks"]["验收"]["start"] == "2027-01-11"


@pytest.mark.parametrize("bad", ["验收", "缺项"])
def test_dependencies_must_be_known_and_acyclic(paths, bad):
    config = json.loads(package("reporting").files["assets/plan.json"])
    config["tasks"][0]["after"] = [bad]
    skill = prepare(paths, "reporting", {"plan.json": json.dumps(config)})
    assert execute(paths, skill / "scripts/schedule.py").returncode != 0
    assert not (paths.root / "outputs/schedule.json").exists()


def test_decimal_sums_keep_ids_missing_and_invalid_apart(paths):
    raw = (
        "部门,币种,金额\n01,CNY,0.10\n1,CNY,NA\n01,CNY,0.20\n01,CNY,0\n"
        "01,CNY,待核\n,CNY,4\n01,USD,-0.50\n1,CNY,\n"
    )
    skill = prepare(
        paths,
        "analysis",
        {"明细.csv": raw, "summary.json": package("analysis").files["assets/summary.json"]},
    )
    result = execute(paths, skill / "scripts/summarize.py")
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)
    assert info["rows"] == 8 and info["unassigned"] == [7]
    first, second, third = info["groups"]
    assert first == dict(group=["01", "CNY"], valid=3, missing=[], invalid=[6], sum="0.30", mean="0.10")
    assert second["group"] == ["1", "CNY"] and second["missing"] == [3, 9]
    assert second["sum"] is None and second["mean"] is None
    assert third["sum"] == "-0.50"


def test_feasibility_before_preferences_and_ties(paths):
    data = json.loads(package("design").files["assets/options.json"])
    data["options"].update(
        {"丁": {"价格": 305}, "甲二": data["options"]["甲"], "戊": {"价格": 300, "续航": 12}}
    )
    skill = prepare(paths, "design", {"options.json": json.dumps(data)})
    result = execute(paths, skill / "scripts/frontier.py")
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)
    assert info["frontier"] == ["甲", "乙", "甲二", "戊"]
    assert info["dominated_by"] == {"丙": "甲"}
    assert info["excluded"] == {"丁": {"conflicts": ["价格"], "missing": ["续航"]}}


def test_delivery_uses_current_exact_bytes_and_can_be_rechecked(paths):
    skill = prepare(paths, "reporting", {})
    folder = paths.root / "outputs"
    (folder / "checks.json").write_bytes((skill / "assets/checks.json").read_bytes())

    def check():
        result = execute(paths, skill / "scripts/check.py")
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    assert not check()["passed"]
    report = folder / "简报.md"
    report.write_text("TODO", encoding="utf-8")
    old = check()
    assert old["files"][0]["issues"] == ["缺少 结论", "含有 TODO"]
    report.write_bytes("结论\r\n保留。".encode())
    new = check()
    assert new["passed"] and new["files"][0]["chars"] == 6 and new["files"][0]["lines"] == 2
    assert old["files"][0]["sha256"] != new["files"][0]["sha256"]
