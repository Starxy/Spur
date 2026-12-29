from collections import Counter

import pytest

from benchmark import single
from spur.config import Paths
from spur.db import transaction


@pytest.mark.parametrize("mode", single.MODES)
def test_single_role_has_matched_tools_new_files_and_no_existing_context(tmp_path, mode):
    paths = Paths(tmp_path, tmp_path / "empty-profile")
    msg = "Return only the number."
    job = single.setup(paths, "codex", mode, msg, {"abc.csv": "a,b\n2,3\n"})
    assert set(job.tools) - {"read_skill"} == {"read_material", *single.TOOLS}
    assert job.member["terminal"] == "off"
    assert job.body == msg
    assert not job.native and not job.team and not job.sent
    assert len(job.materials) == 1
    assert len(job.member["skills"]) == len(single.skills(mode))
    assert ("read_skill" in job.tools) is (mode == "spur")
    with transaction(paths.database, write=False) as db:
        assert db.execute("select count(*) from members").fetchone()[0] == 1
    with pytest.raises(FileExistsError):
        single.setup(paths, "agy", mode, "again", {})


def test_balanced_order_and_no_live_work_on_dry_run(monkeypatch, capsys):
    plan = single.schedule(["a", "b"], ["codex", "agy"], ["native", "spur"])
    assert len({item["name"] for item in plan}) == 8
    assert Counter(t["mode"] for t in plan) == {"native": 4, "spur": 4}
    assert [t["mode"] for t in plan[::2]] == ["native", "spur", "spur", "native"]
    manifest = single.protocol(plan)
    assert manifest["max_model_turns"] == 8
    monkeypatch.setattr(single, "preflight", lambda *_: pytest.fail("dry-run cannot contact provider"))
    single.execute(manifest, ["codex"], None, 1, False)
    assert "max_model_turns" in capsys.readouterr().out
    with pytest.raises(ValueError):
        single.schedule(["a", "a"], ["codex"], ["native"])
