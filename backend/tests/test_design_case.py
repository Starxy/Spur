import json

from spur import design_case, literature, memory, rooms, service, welcome
from spur.config import EFFORT
from spur.db import new_id, transaction
from spur.jobs import claim
from spur.models import Member, Post
from spur.native import prompt

from . import reading_case
from .test_api import make_client
from .test_method_scripts import execute, prepare


def test_design_sample_sources_and_checks(paths):
    data = design_case.sources()
    papers = list(literature.csl_records(data["先例题录.json"]))
    assert len(papers) == 5 and len({literature.doi(r["doi"]) for _, _, r in papers}) == 5
    assert all(r["title"] and r["year"] and not r["abstract"] for _, _, r in papers)
    skill = prepare(paths, "design", data)
    run = execute(paths, skill / "scripts/check_counts.py")
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) == {"endpoints": 9, "invalid": 1, "incomplete": 1}
    rows = json.loads((paths.root / "outputs/counts-check.json").read_text(encoding="utf8"))["rows"]
    assert all(r["bounds"] == [4200, 7200] for r in rows)
    assert rows[2]["missing"] == ["events"] and rows[3]["problems"] == ["eligible > both"]
    assert rows[7]["numbers"]["events"] == 0


def test_two_projects_keep_existing_people_and_materials(paths):
    old = welcome.install(paths, request_team=True, case=reading_case)["room_id"]
    original = rooms.detail(paths.database, old)
    assert original["directory"] is None
    with make_client(paths) as client:
        before = rooms.detail(paths.database, old)
        assert before["directory"]["managed"] and before["directory"]["access"] == "write"
        assert before == {**original, "directory": before["directory"]}
        url = "/api/design-example"
        draft = client.get(url).json()
        assert len(draft["questions"]) == 4 and len(draft["notes"]) == 2
        assert client.post(url, json={}).status_code == 409
        service.save_member(
            paths.database, Member(name="Owen", role="已有成员", runtime="codex", model="m")
        )
        assert client.post(url, json={"version": draft["version"]}).status_code == 409
        assert len(service.overview(paths.database)["rooms"]) == 1
        preview = client.get(url).json()
        room = client.post(url, json={"version": preview["version"]}).json()["room_id"]
        assert client.get(url).json() == {"room_id": room}
        assert client.get("/api/reading-example").status_code == 404
        assert rooms.detail(paths.database, old) == before
        item = rooms.detail(paths.database, room)
        assert item["title"] == design_case.TITLE and not item["posts"]
        assert item["directory"]["path"] != before["directory"]["path"]
        assert [m["name"] for m in item["members"]] == ["Owen 2", "Iris", "Maya"]
        names = {m["member_id"]: m["name"] for m in item["members"]}
        for q, shown in zip(item["questions"], preview["questions"], strict=True):
            assert q["title"] == shown["title"] and q["prompt"] == shown["prompt"]
            assert names[q["owner_id"]] == shown["owner"]
        assert not memory.search(paths.database, memory.Search(room_id=old))["items"]
        assert not memory.search(paths.database, memory.Search())["items"]
        assert len(memory.search(paths.database, memory.Search(room_id=room))["items"]) == 2


def test_fresh_design_uses_restricted_grants_and_reproducible_investigation(paths):
    path = paths.database
    room = welcome.install(paths, case=design_case, python=True, runtime="codex", mixed=True)["room_id"]
    assert room == welcome.install(paths, case=design_case)["room_id"]
    project = rooms.detail(path, room)
    names = {m["id"]: m["name"] for m in service.overview(path)["materials"]}
    with transaction(path, write=False) as db:
        assert not db.execute("SELECT 1 FROM turns").fetchone()
        for member in project["members"]:
            files = [names[i] for i in member["materials"]]
            assert set(files) == set(design_case.ASSIGNMENTS[member["name"]][2])
            assert member["terminal"] == "off"
    question = project["questions"][1]
    ref = question["id"]
    owner = question["owner_id"]
    notes = memory.search(path, memory.Search(view="available", room_id=room, question_id=ref))["items"]
    note = next(n for n in notes if n["question_id"] == ref)
    post = Post(
        native_tools=False,
        id=new_id(),
        kind="assign_task",
        recipients=[owner],
        revision=1,
        body=question["prompt"],
        goal={"question": question["title"]},
        project_question={"id": ref, "version": 1},
        memories=[{"id": note["id"], "version": 1}],
    )
    rooms.send(path, room, post)
    job = claim(paths)
    assert job.member["id"] == owner
    job.connected(new_id(), "isolated", job.member["model"], "start", EFFORT)
    job.sending()
    job.accepted(new_id())
    context = prompt(job, [])
    assert design_case.QUESTION_NOTE in context and design_case.PROJECT_NOTE not in context
    assert "search_literature" in job.tools and "run_python" not in job.tools
    job.finish("done")
