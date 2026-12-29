"""A narrow regression from the group meeting. No native model is needed."""

import json

import pytest

from benchmark import design_meeting
from spur import design_case, rooms
from spur.db import Problem, transaction


def test_meeting_starts_with_only_the_selected_scope(paths):
    key, request = design_meeting.prepare(paths)
    before = rooms.detail(paths.database, key)
    assert before["posts"] == []
    assert request.body == design_case.BRIEF
    rooms.send(paths.database, key, request)
    root = rooms.detail(paths.database, key)["posts"][0]
    assert [m["body"] for m in root["memories"]] == [design_case.PROJECT_NOTE]
    assert root["project_question"]["id"] == before["questions"][3]["id"]


def test_audit_flags_an_observed_wrong_range_without_modifying_original(paths):
    design_meeting.prepare(paths)
    with transaction(paths.database, write=False) as db:
        source = dict(db.execute("SELECT id,sha256 FROM materials WHERE name='终点覆盖.csv'").fetchone())
    turns = [{"sent_at": 1, "scope": {"materials": [source]}}]
    report = {
        "kind": "submit_report",
        "body": "心血管 5,300 人，代谢 4600 人。呼吸行 6,210 名合资格者。见《终点覆盖.csv》第 1–4 行。",
        "evidence": {"facts": []},
    }
    folder = paths.root
    (folder / "turns.json").write_text(json.dumps(turns), encoding="utf-8")
    record = folder / "room.json"
    original = json.dumps({"posts": [report]})
    record.write_text(original, encoding="utf-8")
    result = design_meeting.audit(folder)
    assert result["review"] == ["呼吸"]
    assert [c["file_line"] for c in result["eligible_line_checks"]] == [2, 3, 5]
    assert record.read_text(encoding="utf-8") == original
    corrected = report["body"].replace("1–4", "2–3 行和《终点覆盖.csv》第 5")
    checks = design_meeting.cited_counts(corrected, design_case.COUNTS.encode())
    assert len(checks) == 3 and all(c["covered"] for c in checks)
    assert design_meeting.cited_counts("仅有转述，没有出处", design_case.COUNTS.encode()) == []
    source["sha256"] = "0" * 64
    (folder / "turns.json").write_text(json.dumps(turns), encoding="utf-8")
    with pytest.raises(Problem, match="回执"):
        design_meeting.audit(folder)
