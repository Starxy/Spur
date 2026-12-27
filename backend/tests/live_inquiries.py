"""Opt-in real Ollama exercise. Never invoked by the regular test suite."""

import json

from .database import ROOT
from .service import command
from .test_inquiries import new_study, order, state, submit
from .test_research import desk, edit, snapshot

EXAMPLE = ROOT.parent / "docs/examples/shelving"
QUESTION = "图书馆换了上架顺序，每批书的用时都缩短了吗？如果有变慢的批次，当时发生了什么，怎么复测？"


def run(db, client, study, body):
    submit(client, study, body)
    for _ in range(9):
        process = command(db, "spur.worker", "--once", "--team-reviews", timeout=165)
        assert process.returncode == 0, process.stderr
        result = state(client, study)
        done = [t for t in result["turns"] if t["status"] not in ("queued", "running")]
        print(json.dumps(done[-1], ensure_ascii=False), flush=True)
        if result["state"] != "running":
            break
    assert result["state"] in ("answered", "needs_input")
    assert 3 <= len(done) <= 9 and all(t["status"] in ("done", "revise") and t["requests"] == 1 for t in done)
    revisions = [t for t in done if t["status"] == "revise"]
    for t in revisions:
        assert t["reason"] and not t["answer"]
        assert done[t["step"]]["actor"] == t["actor"] and done[t["step"]]["status"] == "done"
    assert len({t["operationId"] for t in done}) == len(done)
    assert done[0]["answer"]["plan"] and done[-1]["answer"]["cites"]
    return result


def test_live_new_study_and_revised_time(db, desk):
    study = new_study(desk, QUESTION, "同批图书上架用时")
    assert not snapshot(desk, study)["cards"]
    materials = [
        {"name": name, "text": (EXAMPLE / name).read_text(encoding="utf-8")}
        for name in ("用时.csv", "值班记录.txt")
    ]
    old = run(db, desk, study, order(materials=materials))
    materials = [
        {"name": "用时.csv", "text": (EXAMPLE / "复核用时.csv").read_text(encoding="utf-8")},
        {"rev": old["sources"][1]["rev"]},
    ]
    revised = run(db, desk, study, order(parent=old["id"], materials=materials))
    assert state(desk, study, old["id"]) == old
    for inquiry, expected in [(old, [1, 5]), (revised, [0, 6])]:
        observed = [t["observation"] for t in inquiry["turns"] if t["observation"]]
        pairs = next(o for o in observed if o["query"]["tool"] == "compare")
        assert pairs["query"]["columns"] == ["原顺序用时（分钟）", "新顺序用时（分钟）"]
        assert [pairs["facts"]["increased"], pairs["facts"]["decreased"]] == expected
    decision = old["turns"][-1]["answer"]
    assert "B04" in decision["move"]["summary"] and "9" in decision["move"]["summary"]
    assert any(word in decision["move"]["next"] for word in ("复测", "重测", "计时", "对照", "再测", "测量"))
    assert set(decision["cites"]) == {"E1", "E2"}
    assert [t["observation"]["query"]["source"] for t in old["turns"] if t["observation"]] == ["M1", "M2"]
    assert [t["observation"]["query"]["source"] for t in revised["turns"] if t["observation"]] == ["M1"]
    assert old["turns"][0]["observation"]["rows"][3]["change"] == 9
    assert revised["turns"][0]["observation"]["rows"][3]["change"] == -7
    assert revised["sources"][1] == old["sources"][1]
    assert revised["sources"][0]["rev"] != old["sources"][0]["rev"]
    assert any(3 in (t["answer"] or {}).get("lines", []) for t in old["turns"])
    assert old["turns"][-1]["answer"]["move"] != revised["turns"][-1]["answer"]["move"]


def test_live_unrelated_text_only(db, desk):
    study = new_study(desk, "社团通知和场地回信说的是同一个晚上吗？发通知前该改哪里？", "社团观星夜")
    path = ROOT.parent / "docs/examples/stargazing"
    items = [{"name": name, "text": (path / name).read_text(encoding="utf-8")} for name in ("社团通知.md", "场地回信.txt")]
    result = run(db, desk, study, order(materials=items))
    used = {t["observation"]["query"]["source"] for t in result["turns"] if t["observation"]}
    assert used == {"M1", "M2"}
    selected = [t["answer"]["lines"] for t in result["turns"] if t["answer"] and "lines" in t["answer"]]
    assert any(3 in refs for refs in selected)
    summary = json.dumps(result["turns"][-1]["answer"], ensure_ascii=False)
    assert "周五" in summary and "周六" in summary


def test_live_group_means_do_not_supply_a_missing_denominator(db, desk):
    study = new_study(desk, "两座剧场哪家上座率更高？请列出各自平均每场到场人数和上座率。", "两座剧场的上座率")
    path = ROOT.parent / "docs/examples/theatres/到场记录.csv"
    result = run(db, desk, study, order(materials=[{"name": path.name, "text": path.read_text(encoding="utf-8")}]))
    assert result["state"] == "needs_input"
    groups = [t["observation"] for t in result["turns"] if t["observation"]
              and t["observation"]["query"].get("groupBy") == "场馆"]
    assert groups and [(row["group"], row["mean"]) for row in groups[0]["rows"]] == [
        ("春江剧场", 60), ("海棠剧场", 80),
    ]
    conclusion = result["turns"][-1]["answer"]
    assert groups[0]["id"] in conclusion["cites"]
    assert "座位" in str(conclusion) or "容量" in str(conclusion)
    assert "剧场 B" not in str(conclusion) and "剧场 A" not in str(conclusion)

    updated = path.with_name("补齐座位.csv")
    corrected = run(db, desk, study, order(parent=result["id"], materials=[
        {"name": path.name, "text": updated.read_text(encoding="utf-8")},
    ]))
    assert corrected["state"] == "answered"
    observed = [t["observation"] for t in corrected["turns"] if t["observation"]]
    rates = next(o for o in observed if o["query"]["tool"] == "ratio")
    assert [(row["group"], row["percent"]) for row in rates["rows"]] == [("春江剧场", 80), ("海棠剧场", 64)]
    assert rates["id"] in corrected["turns"][-1]["answer"]["cites"]
    summary = corrected["turns"][-1]["answer"]["move"]["summary"].replace(" ", "")
    assert all(x in summary for x in ("春江", "海棠", "80%", "64%"))
    assert state(desk, study, result["id"]) == result


def test_live_pasted_tsv_with_renamed_team(db, desk):
    study = new_study(desk, "回访中哪种问题提得最多？每种问题各有几条记录？", "河边步道回访")
    for key, name in [("lead", "乔安"), ("data", "闻溪")]:
        board = snapshot(desk, study)
        profile = next(person for person in board["agents"] if person["id"] == key)
        edit(desk, {"type": "agent", "revision": board["revision"], "agent": profile | {"name": name}}, study)
    path = ROOT.parent / "docs/examples/walk/回访.tsv"
    current = run(db, desk, study, order(
        revision=3, materials=[{"name": path.name, "text": path.read_text(encoding="utf-8")}],
    ))
    assert current["state"] == "answered"
    assert current["turns"][0]["name"] == "乔安"
    counts = next(t["observation"] for t in current["turns"] if t["observation"]
                  and t["observation"]["query"]["tool"] == "count")
    assert [(r["group"], r["count"]) for r in counts["rows"]] == [
        ("路灯不亮", 4), ("缺少座椅", 2), ("标识不清", 1),
    ]
    assert "路灯不亮" in current["turns"][-1]["answer"]["move"]["summary"]
