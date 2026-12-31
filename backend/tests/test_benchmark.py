"""Non-billable control checks and the five workbench probes from the design review."""

import csv
import io
import json
from statistics import mean

import pytest

from benchmark.cases import cases
from benchmark.review import blind, interval, mask, metrics, usage
from benchmark.run import Trial, write
from spur import rooms, service
from spur.db import Problem, new_id
from spur.jobs import claim
from spur.models import Chat, EditRoom, Message, Post
from spur.native import prompt

from .test_teams import invoke, post, start, submit
from .test_teams import team as team
from .test_work import handoff
from .test_work import lab as lab
from .test_work import start as lab_start


def test_fixed_materials_and_held_out_row():
    suite = cases()
    assert suite["pair"].manifest() == cases()["pair"].manifest()
    assert "registry.csv" not in suite["pair"].files
    assert suite["pair"].oracle["common"] == 47
    a, b = suite["clean"], suite["flip"]
    assert a.files["A.csv"] == b.files["A.csv"] and a.question == b.question
    assert (
        sum(
            x != y
            for x, y in zip(a.files["B.csv"].splitlines(), b.files["B.csv"].splitlines(), strict=True)
        )
        == 1
    )
    assert a.oracle["pass"] and not b.oracle["pass"]
    assert a.oracle["delta"] == pytest.approx(23 / 48)
    assert b.oracle["delta"] == pytest.approx(16 / 48)


def test_reconstruct_station_oracle_from_raw_export():
    study = cases()["stations"]
    latest = {}
    for row in csv.DictReader(io.StringIO(study.files["series.csv"])):
        key = (row["station"], row["period"])
        if key not in latest or int(latest[key]["rev"]) < int(row["rev"]):
            latest[key] = row
    data = [r for r in latest.values() if r["flag"] == "ok"]
    assert len(data) == 124
    diffs = [
        mean(int(r["old"]) - int(r["new"]) for r in data if r["station"] == s)
        for s in sorted({r["station"] for r in data})
    ]
    assert tuple(diffs) == study.oracle["diffs"]
    assert mean(diffs) == 1 and study.oracle["p"] == 237 / 1024


def test_forecast_recomputed_from_rows_not_from_generator():
    case = cases()["forecast"]
    archive = csv.DictReader(io.StringIO(case.files["intervals.csv"]))
    unique = {}
    for row in sorted(archive, key=lambda r: int(r["rev"])):
        unique[row["zone"], row["farm"], row["hour"]] = row
    valid = [r for r in unique.values() if r["flag"] == "ok"]
    assert len(valid) == case.oracle["n"] == 683

    def score(r, model):
        lo, hi, y = int(r["lo_" + model]), int(r["hi_" + model]), int(r["y"])
        return hi - lo + 20 * max(lo - y, 0, y - hi)

    gains = {}
    for zone in "NWSE":
        subset = [r for r in valid if r["zone"] == zone]
        gains[zone] = mean(
            mean(score(r, "A") - score(r, "B") for r in subset if r["farm"] == farm)
            for farm in {r["farm"] for r in subset}
        )
    assert gains == pytest.approx(case.oracle["by_zone"])
    assert mean(gains.values()) > 1 and gains["E"] < -5 and not case.oracle["pass"]


@pytest.mark.parametrize(
    "mode", ["native", "files", "chat", "assign", "mixed", "same", "split", "hint", "read", "write"]
)
def test_benchmark_inputs_contain_no_oracle(paths, mode):
    trial = Trial(paths, mode, "agy")
    case = cases()["pair"]
    trial.submit(case.question, case.files)
    job = claim(paths)
    assert job.body == case.question and not job.native
    assert "0.479" not in prompt(job, []) and "REG-314" not in prompt(job, [])
    assert len(job.materials) == (1 if mode in ("split", "hint") else 3)
    assert ("run_python" in job.tools) == (mode not in ("files", "read", "split", "hint", "write"))
    assert bool(job.member["instructions"]) == (mode == "hint")


def test_token_scope_and_missing_receipts():
    previous = {}

    def turn(rt, n, resume=False):
        return {"runtime": rt, "native_id": rt, "usage": {"totalTokens": n}, "resuming": resume}

    assert usage([turn("codex", 40), turn("agy", 40)], previous) == {"codex": 40, "agy": 40}
    assert usage([turn("codex", 55, True), turn("agy", 55, True)], previous) == {"codex": 15, "agy": 55}
    assert usage([turn("codex", 5, True)], previous) == {"codex": None}
    assert usage([turn("codex", 5, True)], {}) == {"codex": None}
    assert usage([turn("agy", None)], {}) == {"agy": None}
    assert "private" not in mask("[来源](file:///C:/private/review.py)")


def test_review_counts_python_successes_in_old_and_new_records(monkeypatch):
    titles = [
        "Python 回执 · 退出码 0",
        "Python 运行结果 · 退出码 0",
        "Python 运行结果 · 退出码 1",
        "送审脚本运行结果 · 退出码 0",
    ]
    turn = {
        "runtime": "codex",
        "resuming": False,
        "status": "done",
        "seconds": 1,
        "tools": ["run_python", "replay_python"],
        "events": [{"kind": "output", "title": title} for title in titles],
    }
    trial = {"mode": "chat", "runtime": "codex", "key": "run", "started": "time"}
    sample = ("id", "pair", trial, {"turns": [turn]})
    monkeypatch.setattr("benchmark.review.samples", lambda paths: [sample])
    assert next(metrics([], {}))["items"][0]["successful_runs"] == 2


def test_blind_review_counts_missing_delivery_and_rejects_duplicate(tmp_path):
    key = "pair-chat-codex-1"
    write(
        tmp_path / "plan.json",
        {"schedule": [["pair", "chat", "codex", 1]], "cases": {"pair": {"update": "继续"}}},
    )
    (tmp_path / key).mkdir()
    write(
        tmp_path / key / "attempt.json",
        {
            "key": key,
            "mode": "chat",
            "runtime": "codex",
            "started": "time",
            "finished": "time",
            "stages": [{"answer": "Codex 说明 U048", "turns": [], "seconds": 1}],
        },
    )
    items = blind([tmp_path])
    assert len(items) == 2 and "codex" not in json.dumps(items).lower()
    marks = {i["id"]: "111111" for i in items if i["answer"]}
    first, second = metrics([tmp_path], marks)
    assert first["all"] == 1 and second["passed"] == [0] * 6 and second["median_s"] is None
    assert interval(3, 3) == [0.4385, 1.0]
    with pytest.raises(ValueError, match="重复"):
        blind([tmp_path, tmp_path])


def test_new_commission_does_not_implicitly_share_a_private_report(paths, team):
    *_, lead, _, _ = team
    post(team, body="决定 K-17")
    j = start(paths, lead)
    report = submit(j, "submit_report", "暂缓 U048")["id"]
    j.finish("done")
    public = post(team, kind="decision", recipients=[], body="补充材料 D2")
    with pytest.raises(Problem, match="公开"):
        post(team, quote_post=report)
    post(team, body="继续")
    next_job = start(paths, lead)
    assert j.session != next_job.session
    assert not any(s in prompt(next_job, []) for s in ("K-17", "U048", "D2"))
    next_job.finish("done")
    post(team, quote_post=public.id)
    assert "D2" in prompt(start(paths, lead), [])


def test_delivery_completeness_is_not_numeric_verification(paths, lab):
    _, _, lead, _, reviewer, _ = lab
    back, ids, _ = handoff(paths, lab)
    task = submit(back, "request_review", member_id=reviewer, artifact_ids=ids)["id"]
    back.finish("done")
    check = lab_start(paths, reviewer)
    texts = [invoke(check, "read_artifact", id=item)["text"] for item in ids]
    assert "sum\n30\n" in texts
    submit(check, "submit_result", "合计 30", task_id=task, verdict="verified")
    check.finish("done")
    lead_job = lab_start(paths, lead)
    result = submit(lead_job, "submit_report", "合计 300")
    # A complete delivery is never counted by the benchmark as a correct answer.
    assert result["state"] == "submitted" and not result["delivery_check"]["incomplete"]
    assert not result["delivery_check"].get("claim_verified")
    assert "300" in rooms.detail(paths.database, lab[0])["posts"][-1]["body"]
    lead_job.finish("done")


def test_entry_points_do_not_expand_member_permissions(paths, lab):
    key, form, _, writer, *_ = lab
    db = paths.database
    chat = service.create_chat(db, Chat(member_id=writer))
    service.send(db, chat["id"], Message(native_tools=False, id=new_id(), revision=1, body="计算"))
    single = claim(paths)
    assert single.member["terminal"] == "write" and "run_python" in single.tools
    single.finish("done")

    def ask(kind, rev):
        rooms.send(
            db,
            key,
            Post(
                native_tools=False,
                id=new_id(),
                revision=rev,
                kind=kind,
                body="计算",
                recipients=[writer],
            ),
        )
        return claim(paths)

    group = ask("message", 1)
    assert group.tools == ["read_material"] and group.member["terminal"] == "off"
    group.finish("done")
    direct = ask("assign_task", 1)
    assert set(single.tools) <= set(direct.tools)
    direct.finish("done", answer="只有文字")
    assert not claim(paths) and service.overview(db)["rooms"][0]["pending"] == 1
    edited = form.model_dump()
    edited["members"][1] = {"member_id": writer, "revision": 1}
    rooms.save(db, EditRoom(revision=1, **edited), key)
    limited = ask("assign_task", 2)
    assert "run_python" not in limited.tools and limited.member["terminal"] == "off"


@pytest.mark.parametrize("record_only", [True, False])
def test_record_and_effective_correction(paths, team, record_only):
    lead = team[3]
    original = post(team)
    j = start(paths, lead)
    if record_only:
        post(team, kind="decision", recipients=[], body="改成 M2")
    else:
        post(team, kind="follow_up", body="改成 M2", reply_to=original.id)
    result = submit(j, "submit_report", "按 M1")
    assert ("error" in result) is not record_only
    j.finish("done")
    if record_only:
        assert not claim(paths)
    else:
        assert "M2" in start(paths, lead).body


def test_two_returns_visible_only_after_delivery(paths, team):
    lead, left, right = team[3:]
    post(team)
    j = start(paths, lead)
    tasks = [submit(j, "assign_task", member_id=m)["id"] for m in (left, right)]
    j.finish("done")
    for m, task, token in zip((left, right), tasks, ("result-alpha", "result-beta"), strict=True):
        j = start(paths, m)
        submit(j, "submit_result", token, task_id=task)
        j.finish("done")
    first = start(paths, lead)
    assert "result-alpha" in first.body and "result-beta" not in prompt(first, [])
    assert "error" in submit(first, "submit_report")
    first.finish("done")
    second = start(paths, lead)
    assert "result-beta" in second.body and submit(second, "submit_report")["state"] == "submitted"


@pytest.mark.parametrize("runtime", ["codex", "agy"])
@pytest.mark.parametrize("mode", ["assign", "mixed"])
def test_paired_reports_fork_the_same_immutable_stage(paths, monkeypatch, runtime, mode):
    from benchmark.run import attempt, branch_order
    from spur import worker
    from spur.db import transaction

    records = []

    class Local:
        def __init__(self, root):
            self.paths = root

        def execute(self, job):
            from spur.workspace import prepare_files

            # Match the real worker: workspace preparation follows the active
            # connection's database, not just the in-memory job.
            _, sources = prepare_files(self.paths, job.session, job.materials, True)
            assert len(sources) == len(job.materials)
            data = job.team["data"]
            assert not job.native
            job.connected(new_id(), "synthetic", job.member["model"], "start", "high")
            job.sending()
            job.accepted(new_id())
            records.append((job.path, job.session, job.body, job.materials, data))
            if job.path.parent.name == "new":
                return {"status": "failed", "error": "control failed"}
            args = {"task_id": data["task_id"]} if mode == "assign" else {}
            assert submit(job, "submit_result" if args else "submit_report", "首轮 47 对", **args)["id"]
            return {"status": "done", "answer": "本轮已提交结果"}

    monkeypatch.setattr(worker, "Connections", Local)
    write(
        paths.root / "plan.json",
        {
            "schedule": [["pair", mode, runtime, 1]],
            "paired_reports": True,
            "cases": {"pair": cases()["pair"].manifest()},
        },
    )
    attempt(paths, {}, "pair", mode, runtime, 1, paired_reports=True)
    assert len({row[1] for row in records}) == 3
    assert len({row[0] for row in records}) == 3
    branches = {r[0].parent.name: r for r in records[1:]}
    assert list(branches) == branch_order(runtime, 1) == branch_order(runtime, 2)[::-1]
    assert "research_goal" not in branches["new"][-1]
    assert "0.41" in str(branches["carry"][-1]["research_goal"])
    assert branches["carry"][-1]["previous_work"]["report"]["body"] == "首轮 47 对"
    for path, _, body, ids, _ in branches.values():
        assert body == cases()["pair"].update and len(ids) == 4
        with transaction(path, write=False) as db:
            assert (
                dict(db.execute("SELECT name,sha256 FROM materials"))
                == cases()["pair"].manifest()["files"]
            )
            assert db.execute("SELECT count(*) FROM rooms").fetchone()[0] == 1
    with transaction(records[0][0], write=False) as db:
        assert db.execute("SELECT count(*) FROM materials").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM goals").fetchone()[0] == 0
    answers = blind([paths.root])
    assert len(answers) == 3 and sum(bool(x["answer"]) for x in answers) == 2
    marks = {x["id"]: "111111" for x in answers if x["answer"]}
    results = {result["mode"]: result for result in metrics([paths.root], marks)}
    assert results[mode]["n"] == 1 and results[mode + "+carry"]["all"] == 1
    assert results[mode + "+new"]["passed"] == [0] * 6
    assert results[mode + "+new"]["items"][0]["statuses"] == ["failed"]
