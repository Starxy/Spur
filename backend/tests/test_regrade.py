import json

import pytest

from benchmark import office_grade, office_run, regrade, single
from benchmark.office_cases import CASES
from benchmark.run import write
from spur.config import DEFAULT_MODELS, EFFORT, Paths
from spur.db import new_id, transaction
from spur.materials import digest
from tests.test_teams import invoke


@pytest.fixture
def study(tmp_path, monkeypatch):
    task = CASES["meeting"]
    plan = single.protocol(single.schedule(["meeting"], ["codex"], ["spur"]))
    plan["questions"] = {
        "meeting": {
            "group": "office",
            "sha256": digest(task.ask.encode()),
            "files": {k: digest(v.encode()) for k, v in task.files.items()},
        }
    }
    write(tmp_path / "plan.json", plan)

    def deliver(job, _):
        job.version = "test"
        job.connected(new_id(), "test", DEFAULT_MODELS["codex"], "thread/start", EFFORT)
        job.sending(role="test", prompt=job.body)
        job.accepted(new_id())
        data = json.dumps(office_grade.JSON["slots.json"])
        assert "error" not in invoke(job, "write_output", name="slots.json", text=data)
        job.usage = {"totalTokens": 106}
        job.finish("done", answer="slots.json")

    monkeypatch.setattr(single.worker, "deliver", deliver)
    trial = plan["schedule"][0]
    name = trial["name"]
    base = Paths(tmp_path, tmp_path / "disabled")
    turn = single.solve(base, {}, name, "codex", "spur", task.ask, task.files)
    db = tmp_path / name / base.database.name
    grade = office_run.assess(db, "meeting", turn)
    assert grade["pass"]
    write(db.parent / "score.json", {**trial, "status": "done", "grade": grade})
    return db


def test_regrade_uses_read_only_receipts_and_no_response_content(study):
    rows = regrade.verify(study.parents[1])
    (row,) = regrade.summarize(rows)
    assert row["passed"] == row["n"] == 1 and row["tokens"] == 106
    assert "slots.json" not in json.dumps(rows)
    score = study.parent / "score.json"
    score.write_text("{}", "utf-8")
    with pytest.raises(ValueError, match="重判"):
        regrade.verify(study.parents[1])
    score.unlink()
    with pytest.raises(ValueError, match="未计分"):
        regrade.verify(study.parents[1])


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE turns SET body='new'",
        "UPDATE context_receipts SET method='thread/resume'",
        "UPDATE context_receipts SET scope_json='{}'",
        "UPDATE materials SET data=x'32'",
        "UPDATE artifacts SET data=x'31'",
    ],
)
def test_changed_record_does_not_disappear_from_denominator(study, sql):
    with transaction(study) as db:
        db.execute(sql)
    with pytest.raises(ValueError, match="未计分"):
        regrade.verify(study.parents[1])


def test_alternate_reading_cannot_change_primary_or_drop_any_issue():
    reply = "totals.csv issues.csv"
    raw = office_grade.CSV["totals.csv"].replace("\n", "\n,CNY,1,0,0,8.35,8.35\n", 1)
    files = {"totals.csv": raw.encode(), "issues.csv": office_grade.CSV["issues.csv"].encode()}
    assert regrade.alternate_totals(reply, files)
    assert not office_grade.grade("totals", reply, files)["pass"]
    assert not regrade.alternate_totals("", files)
    assert not regrade.alternate_totals(
        reply, {**files, "totals.csv": raw.replace("8.35", "8.34").encode()}
    )
    assert not regrade.alternate_totals(reply, {"totals.csv": raw.encode()})
