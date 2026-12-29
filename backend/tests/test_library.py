"""The project library is a grant of immutable versions, not a new file mount."""

import json

import pytest
from pydantic import ValidationError

from spur import materials, native, research_tools, rooms, service
from spur.db import Problem, init, transaction
from spur.models import EditRoom, Member, Participant, Room

from .test_teams import invoke, post, start, submit


def library(paths, count=18):
    db = paths.database
    tools = ["search_material", "search_literature", "record_finding"]
    with transaction(db) as conn:
        author = service.save_member(
            conn, Member(name="知夏", role="汇报", runtime="codex", model="synthetic", tools=tools)
        )["id"]
        other = service.save_member(
            conn, Member(name="小秋", role="观察", runtime="agy", model="synthetic", tools=tools)
        )["id"]
        versions = [
            materials.upload(
                conn, "记录.md", f"第{i}版\n轨迹{1000 + i} ΔΤ\nCalibration + gap {i}\n".encode()
            )
            for i in range(count)
        ]
        direct = materials.upload(conn, "要点.txt", b"calibration")
        secret = materials.upload(conn, "不可见.md", "受限正文 Calibration 轨迹".encode())
        form = Room(
            title="合成练习",
            kind="project",
            goal="比较",
            lead_id=author,
            members=[
                Participant(
                    member_id=author,
                    revision=1,
                    tools=tools,
                    materials=[direct["id"]],
                    library=[m["id"] for m in versions],
                ),
                Participant(member_id=other, revision=1, materials=[secret["id"]]),
            ],
        )
        key = rooms.save(conn, form)["id"]
    return (db, key, form, author, other), versions, direct, secret


def test_library_returns_only_requested_hits_and_a_reproducible_receipt(paths):
    team, versions, direct, secret = library(paths)
    path, key, _, lead, other = team
    root = post(team)
    job = start(paths, lead)
    assert "search_library" in job.tools and job.materials == [direct["id"]]
    prompt = native.prompt(job, [direct])
    assert "18" in prompt and "search_library" in prompt
    assert not any(m["name"] in prompt or m["id"] in prompt for m in versions + [secret])
    target = versions[4]
    args = dict(terms=["轨迹1004", "CALIBRATION"], match="all")
    result = invoke(job, "search_library", **args)
    assert result["total_hits"] == 1 and result["scope_count"] == 19 and "scope" not in result
    (hit,) = result["results"]
    assert hit["id"] == target["id"] and hit["sha256"] == target["sha256"]
    assert hit["line"] == 2 and hit["matched"] == args["terms"]
    read = invoke(job, "read_material", id=hit["id"], offset=hit["start"], length=len(hit["excerpt"]))
    assert read["text"] == hit["excerpt"]
    assert invoke(job, "search_library", **args)["receipt"] == result["receipt"]
    assert not invoke(job, "search_library", terms=["受限"])["results"]
    for args in (dict(terms=["受限"], ids=[secret["id"]]), dict(ids=[direct["id"], secret["id"]])):
        denied = invoke(job, "search_library", **args)
        assert "error" in denied and secret["id"] not in str(denied)
    assert "error" in invoke(job, "read_material", id=secret["id"])
    assert invoke(
        job,
        "record_finding",
        kind="finding",
        body="已找到",
        request_id="1",
        receipt=result["receipt"],
        hit=1,
    )["id"]
    assert "error" in invoke(
        job,
        "record_finding",
        kind="finding",
        body="已找到",
        request_id="2",
        receipt=result["receipt"],
        hit=2,
    )
    with transaction(path, write=False) as db:
        log = research_tools.detail(db, result["receipt"])
        assert len(log["result"]["scope"]) == 19
        assert secret["id"] not in json.dumps(log)
        scope = json.loads(
            db.execute("SELECT scope_json FROM context_receipts WHERE turn_id=?", (job.id,)).fetchone()[
                0
            ]
        )
        assert [v["id"] for v in scope["materials"]] == [direct["id"]]
        assert {v["id"] for v in scope["library"]} == {v["id"] for v in versions}
    assert submit(job, "assign_task", member_id=other)["id"]
    job.finish("done")
    peer = start(paths, other)
    assert "search_library" not in peer.tools and "error" in invoke(
        peer, "search_library", terms=["轨迹"]
    )
    assert "error" in invoke(peer, "read_material", id=target["id"])
    assert all(v["name"] not in str(peer.team) for v in versions)
    assert root.id == rooms.detail(path, key)["posts"][0]["id"]


def test_catalog_paginates_by_version_and_does_not_expand_literature_call(paths):
    team, versions, direct, secret = library(paths)
    post(team)
    job = start(paths, team[3])
    for args, expected in [
        ({}, 19),
        (dict(terms=[".MD"]), 18),
        (dict(terms=["Δτ"]), 18),
        (dict(terms=["轨迹"]), 18),
        (dict(terms=["cAL"]), 19),
        (dict(terms=["+ gap 1"]), 9),
        (dict(terms=["受限正文"]), 0),
        (dict(terms=['"OR"']), 0),
        (dict(terms=["("]), 0),
    ]:
        seen = set()
        offset = 0
        while offset is not None:
            res = invoke(job, "search_library", offset=offset, **args)
            assert res["total_hits"] == expected and len(res["results"]) <= 8
            assert secret["name"] not in str(res) and secret["id"] not in str(res)
            for v in res["results"]:
                assert v["id"] not in seen
                seen.add(v["id"])
            offset = res["next_offset"]
        assert len(seen) == expected
    table = invoke(job, "search_literature", terms=["calibration"])
    assert [s["id"] for s in table["scope"]] == [direct["id"]]
    selected = invoke(job, "search_literature", terms=["轨迹"], ids=[versions[1]["id"]])
    assert selected["total_hits"] == 1
    for arg in (
        {"terms": "a"},
        {"terms": [""]},
        {"offset": True},
        {"terms": ["a"] * 7},
        {"ids": [direct["id"]] * 2},
    ):
        assert "error" in invoke(job, "search_library", **arg)


def test_grant_change_during_search_never_saves_or_returns_a_hit(paths, monkeypatch):
    team, versions, *_ = library(paths)
    post(team)
    job = start(paths, team[3])
    evaluate = research_tools.evaluate

    def revoke(*args):
        out = evaluate(*args)
        with transaction(job.path) as db:
            db.execute("DELETE FROM grants WHERE material_id=?", (versions[1]["id"],))
        return out

    monkeypatch.setattr(research_tools, "evaluate", revoke)
    result = invoke(job, "search_library", terms=["轨迹1001"])
    assert "error" in result and "轨迹" not in str(result)
    with transaction(job.path, write=False) as db:
        assert not db.execute("SELECT 1 FROM research_runs").fetchall()


def test_library_never_in_group_or_after_withdrawal_and_edit_is_versioned(paths):
    team, versions, direct, _ = library(paths)
    path, key, form, lead, _ = team
    post(team, kind="message")
    group = start(paths, lead)
    assert not group.team["tools"] and group.materials == [direct["id"]]
    assert "error" in invoke(group, "read_material", id=versions[0]["id"])
    assert "search_library" not in group.tools
    group.finish("done")
    post(team)
    old = start(paths, lead)
    assert invoke(old, "search_library", terms=["轨迹"])["total_hits"] == 18
    edit = EditRoom(**form.model_dump(), revision=1)
    assert rooms.save(path, edit, key)["revision"] == 1
    edit.members[0].library = []
    assert rooms.save(path, edit, key)["epoch"] == 2
    with pytest.raises(Problem):
        invoke(old, "search_library", terms=["轨迹"])
    post(team, revision=2)
    current = start(paths, lead)
    assert "search_library" not in current.tools
    assert "error" in invoke(current, "search_library", terms=["轨迹"])
    assert "error" in invoke(current, "read_material", id=versions[0]["id"])
    assert current.session != old.session
    for update in ({"tools": []}, {"library": [direct["id"]]}, {"library": [versions[0]["id"]] * 2}):
        raw = form.model_dump()
        raw["members"][0].update(update)
        with pytest.raises(ValidationError):
            Room.model_validate(raw)
    with pytest.raises(ValidationError):
        Room.model_validate({**form.model_dump(), "kind": "group", "lead_id": None})


def test_backfill_quoted_queries_short_words_and_damaged_original(paths):
    db = paths.database
    with transaction(db) as conn:
        legacy = materials.upload(conn, "旧材料.txt", '引言\nß号 特殊"OR"符号 轨迹'.encode())
        conn.execute("DROP TABLE material_search")
        conn.execute("DROP TABLE indexed_materials")
        conn.execute("PRAGMA user_version=18")
    init(db)
    init(db)
    team, *_ = library(paths, 1)
    _, key, form, lead, _ = team
    edit = EditRoom(**form.model_dump(), revision=1)
    edit.members[0].library.append(legacy["id"])
    rooms.save(db, edit, key)
    post(team, revision=2)
    job = start(paths, lead)
    for term in ('特殊"OR"符号', "SS号", "ß", "轨迹"):
        (hit,) = invoke(job, "search_library", terms=[term], ids=[legacy["id"]])["results"]
        assert hit["line"] == 2
    with transaction(db) as conn:
        conn.execute("UPDATE materials SET data=? WHERE id=?", (b"damaged", legacy["id"]))
    assert "error" in invoke(job, "search_library", terms=["符号"])


def test_large_collection_filters_before_ranking_and_only_stages_attachments(paths):
    from spur.workspace import prepare_files

    team, versions, direct, secret = library(paths, 256)
    path, key, form, lead, _ = team
    with transaction(path) as db:
        extra = [
            materials.upload(db, "记录.md", f"正文 {n} Calibration".encode())["id"] for n in range(11)
        ]
        for n in range(300):
            materials.upload(db, "记录.md", f"未授权{n} 轨迹1234 Calibration".encode())
    edit = EditRoom(**form.model_dump(), revision=1)
    edit.members[0].materials.extend(extra)
    rooms.save(path, edit, key)
    post(team, revision=2)
    job = start(paths, lead)
    folder, entries = prepare_files(paths, job.session, job.materials, True)
    mounted = {direct["id"], *extra}
    assert {e["id"] for e in entries} == mounted
    assert len(list((folder / "inputs").iterdir())) == 12
    answer = invoke(job, "search_library", terms=["轨迹1234", "Calibration"])
    assert answer["total_hits"] == 268 and answer["results"][0]["id"] == versions[234]["id"]
    assert len(answer["results"]) == 8 and answer["next_offset"] == 8
    assert "未授权" not in str(answer) and len(str(answer)) < 6500
    seen = []
    for offset in range(0, 268, 8):
        page = invoke(job, "search_library", terms=["Calibration"], offset=offset)
        assert page["next_offset"] == (offset + 8 if offset + 8 < 268 else None)
        seen.extend(m["id"] for m in page["results"])
    assert len(seen) == 268 and set(seen) == mounted | {m["id"] for m in versions}
    assert len(invoke(job, "search_library", offset=264)["results"]) == 4
    over = form.model_dump()
    over["members"][0]["library"].append(secret["id"])
    with pytest.raises(ValidationError):
        Room.model_validate(over)


def test_search_multiple_attachments_without_a_library_and_tampering(paths):
    team, versions, direct, _ = library(paths, 1)
    path, key, form, lead, _ = team
    edit = EditRoom(**form.model_dump(), revision=1)
    edit.members[0].materials.append(edit.members[0].library.pop())
    rooms.save(path, edit, key)
    post(team, revision=2)
    job = start(paths, lead)
    assert {m["id"] for m in invoke(job, "search_library", terms=["Calibration"])["results"]} == {
        direct["id"],
        versions[0]["id"],
    }
    with transaction(path) as db:
        db.execute("UPDATE materials SET extracted=? WHERE id=?", ("Tampered Calibration", direct["id"]))
    assert "校验失败" in invoke(job, "search_library", terms=["calibration"])["error"]
