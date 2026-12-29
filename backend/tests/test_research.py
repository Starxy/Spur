"""Snapshots from local research tools keep their scope after a researcher revokes a grant."""

from concurrent.futures import ThreadPoolExecutor

from spur import research_tools, service
from spur.db import init, transaction
from spur.models import Access

from .test_api import make_client
from .test_literature import desk
from .test_teams import invoke


def test_record_is_historical_and_not_replayed_on_read(paths):
    job, ids, chat = desk(paths, {"article.md": "One telescope saw a rift."})
    result = invoke(job, "search_literature", terms=["rift"])
    job.finish("done")
    service.set_access(job.path, chat, Access(revision=2, materials=[]))
    init(job.path)
    turn = service.conversation(job.path, chat)["turns"][0]
    ref = turn["research"][0]
    assert ref["id"] == result.pop("receipt") and "rift" in ref["summary"]
    assert "telescope" not in str(ref)
    with make_client(paths) as api:
        url = f"/api/research/{ref['id']}"
        record = api.get(url).json()
        assert record["result"] == result
        assert record["result"]["scope"][0]["id"] == ids[0]
        assert record["query"]["terms"] == ["rift"] and record["sha256"] == ref["sha256"]
        assert api.get(url).json() == record
        with transaction(job.path) as db:
            assert db.execute("SELECT count(*) FROM turns").fetchone()[0] == 1
            db.execute("UPDATE research_runs SET payload_json='{}'")
        assert api.get(url).status_code == 409


def test_identical_calls_share_one_snapshot_even_if_received_concurrently(paths):
    job, ids, chat = desk(paths, {"data.csv": "id\nA\nB"}, ["inspect_tables"])

    def scan(_):
        return invoke(job, "inspect_tables", ids=ids, keys=["id"])

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(scan, range(3)))
    assert len({r["receipt"] for r in results}) == 1
    other = invoke(job, "inspect_tables", ids=ids)
    assert other["receipt"] != results[0]["receipt"]
    turn = service.conversation(job.path, chat)["turns"][0]
    assert len(turn["research"]) == 2
    assert len([e for e in turn["events"] if e["kind"] == "read"]) == 2


def test_revocation_during_research_does_not_leak_or_persist_result(paths, monkeypatch):
    job, ids, _ = desk(paths, {"draft.md": "restricted"})
    original = research_tools.evaluate

    def revoke(*args):
        result = original(*args)
        with transaction(job.path) as db:
            db.execute("DELETE FROM grants WHERE material_id=?", (ids[0],))
        return result

    monkeypatch.setattr(research_tools, "evaluate", revoke)
    denied = invoke(job, "search_literature", terms=["restricted"])
    assert "error" in denied and "restricted" not in str(denied)
    with transaction(job.path, write=False) as db:
        assert not db.execute("SELECT * FROM research_runs").fetchall()


def test_previous_database_keeps_pending_work_and_gains_no_receipts(paths):
    job, _, _ = desk(paths, {"draft.md": "example"}, ready=False)
    with transaction(job.path) as db:
        before = list(map(tuple, db.execute("SELECT * FROM turns")))
        db.execute("DROP TABLE research_runs")
        db.execute("PRAGMA user_version=7")
    init(job.path)
    init(job.path)
    with transaction(job.path, write=False) as db:
        assert list(map(tuple, db.execute("SELECT * FROM turns"))) == before
        assert not db.execute("SELECT * FROM research_runs").fetchall()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
