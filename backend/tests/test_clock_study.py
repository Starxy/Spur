"""Check the public example, its frozen scoring, and the boundaries of the live driver."""

import csv
import io
import json
import math
import sys

import pytest

from benchmark import clock_audit, clock_case, clock_project, clock_reproduce, clock_review, clock_run
from spur import rooms, worker
from spur.db import Problem, transaction
from spur.jobs import claim


def test_plans_do_not_start_a_model_or_build_a_workbench(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(worker.Connections, "inspect", lambda *_: pytest.fail("sent a live request"))
    for module in (clock_run, clock_project, clock_review):
        monkeypatch.setattr(sys, "argv", ["probe"])
        module.main()
        plan = json.loads(capsys.readouterr().out)
        assert plan["models"]
        if module is clock_review:
            assert len(plan["items"]) == 4 and sum(row[-1] for row in plan["items"]) == 2
            for runtime in plan["models"]:
                assert {
                    plan["first"][i] for i, row in enumerate(plan["items"]) if row[0] == runtime
                } == {"plain", "review"}
        if module is clock_run:
            assert [c["variant"] for c in plan["cases"]] == [0, 1]
            assert plan["cases"][0]["inputs"][0] == plan["cases"][1]["inputs"][0]
            assert len(plan["cases"][0]["inputs"][2]) == 1
    assert not (tmp_path / "SpurBench").exists()


@pytest.mark.parametrize("variant", [0, 1])
def test_clock_oracle_keeps_complete_paired_rows_and_registered_comparator(variant):
    sources, frozen, change = clock_case.releases(variant)
    assert not any("留出预测" in k for k in sources)
    assert "参与过" not in "".join(sources.values()) and "参与过" in change[clock_case.REGISTRY]
    data = list(csv.DictReader(io.StringIO(frozen[clock_case.PREDICTIONS])))
    expected = clock_case.expected(variant)
    assert expected[0]["checks"] == "100010" and expected[0]["studies"] == 7
    assert [d["decision"] for d in expected[1:]] == ["advance", "advance" if variant else "stop"]
    for index, n in ((1, 583), (2, 291)):
        rows = [r for r in data if r["p2"] and (index == 1 or r["batch"] == "A")]
        assert len(rows) == n == expected[index]["n"]
        losses = [sum((float(r[f"p{i}"]) - int(r["y"])) ** 2 for r in rows) / n for i in range(4)]
        assert losses == pytest.approx(expected[index]["brier"])
        assert math.isclose(losses[1] - losses[3], expected[index]["d"])


def test_strict_grade_and_numeric_equivalence_differ_only_for_integral_counts():
    expected = {"n": 20, "events": 2, "brier": [0.2, 0.13], "decision": "hold"}
    same = clock_audit.score('草稿 {"n":7}\n' + json.dumps(dict(expected, n=20.0)), expected)
    assert same["strict"] == 3 and same["format_only"] == ["n"] and not same["wrong"]
    bad = clock_audit.score(
        '{"n":20.03,"events":true,"brier":[0.2,0.14],"decision":"advance"}', expected
    )
    assert bad["strict"] == bad["equivalent"] == 0
    assert clock_audit.score("", expected)["strict"] == 0


def test_replay_preserves_strict_file_check_and_qualifies_only_identical_repeats(tmp_path, monkeypatch):
    monkeypatch.setattr(clock_audit, "prepare_files", lambda *_: (tmp_path, []))
    monkeypatch.setattr(clock_audit.experiments, "execute", lambda *_: {"exit_code": 0, "stdout": "ok"})
    monkeypatch.setattr(
        clock_audit.experiments, "output_versions", lambda *_: ({"result.csv": "abc"}, [])
    )
    receipt = {"outputs": [], "stdout": "ok", "skipped": False}
    previous = dict(receipt, outputs=[{"name": "result.csv", "sha256": "abc"}])
    assert clock_audit.replay(None, b"", previous, [], None) == {
        "exit": 0,
        "stdout": True,
        "files": True,
    }
    repeated = clock_audit.replay(None, b"", receipt, [], previous)
    assert not repeated["files"] and repeated["unchanged_repeat"]
    different = dict(previous, outputs=[{"name": "result.csv", "sha256": "xyz"}])
    for prior in (None, different, dict(previous, skipped=True)):
        result = clock_audit.replay(None, b"", receipt, [], prior)
        assert not result["files"] and "unchanged_repeat" not in result
    assert not clock_audit.replay(None, b"", dict(previous, skipped=True), [], None)["files"]


@pytest.mark.parametrize("start", [0, 2])
def test_open_question_matches_people_and_withholds_diagnosis(start):
    plans = [clock_case.plan(index, open_question=True) for index in (start, start + 1)]
    assert plans[0]["questions"] == plans[1]["questions"]
    assert [p["contaminated"] for p in plans] == [False, True]
    assert plans[0]["expected"][0]["decision"] == ("stop" if start == 0 else "advance")
    assert plans[1]["expected"][0]["decision"] == "advance"
    tables = []
    for p in plans:
        (inputs,) = clock_case.open_inputs(p["variant"])
        assert set(inputs) == {clock_case.REGISTRY, clock_case.PREDICTIONS}
        assert all("泄漏" not in text for text in [*inputs.values(), *p["questions"]])
        tables.append(list(csv.DictReader(io.StringIO(inputs[clock_case.PREDICTIONS]))))
    for original, changed in zip(*tables, strict=True):
        assert {k for k in original if original[k] != changed[k]} == (
            set() if original["batch"] == "A" else {"p3"}
        )
        if original["batch"] != "A":
            assert int(float(changed["p3"]) > 0.5) == int(original["y"])


def test_setup_separates_literature_training_features_and_held_out_labels(paths):
    plan = clock_project.setup(paths)
    room = rooms.detail(paths.database, plan["room_id"])
    assert len(room["posts"]) == 1
    assert room["posts"][0]["project_question"]["id"] == plan["question"]
    with transaction(paths.database, write=False) as db:
        names = {mid: name for mid, name in db.execute("SELECT id,name FROM materials")}
        assert set(names.values()) == set(clock_project.inputs()) and "盲评.csv" not in names.values()
    by_role = [{names[key] for key in member["materials"]} for member in room["members"]]
    assert by_role[0] == {"试验约定.md"}
    assert by_role[1] == {"试验约定.md", "先例题录.json", "补充题录.json", "阅读笔记.md"}
    assert by_role[2] == {"试验约定.md", "development.csv", "unlabelled.csv"}
    owner = claim(paths)
    assert "assign_task" in owner.tools and owner.team["data"]["kind"] == "brief"
    assert not owner.native_tools and not owner.directory
    assert not claim(paths)
    with pytest.raises(Problem, match="正式报告"):
        clock_project.reveal(paths, plan)


def test_labels_cannot_be_joined_to_partial_duplicate_or_invalid_predictions():
    files, labels = clock_project.data()
    training = list(csv.DictReader(io.StringIO(files["development.csv"])))
    test = list(csv.DictReader(io.StringIO(files["unlabelled.csv"])))
    assert len(training) == 2000 and len({r["pid"] for r in training}) == 2000
    assert sum(r["split"] == "CLOCK" and not r["y"] for r in training) == 800
    assert not set(labels).intersection(r["pid"] for r in training)
    assert all("y" not in r for r in test) and {r["pid"] for r in test} == set(labels)
    rows = ["pid,p0,p1,p2,p3"] + [pid + ",0.25000000" * 4 for pid in labels]
    predictions = "\n".join(rows)
    joined, result = clock_project.evaluate(predictions.encode())
    assert len(joined.splitlines()) == 801
    assert result["n"] == 800 and result["events"] == 211 and result["decision"] == "stop"
    bad = [
        "\n".join(rows[:-1]),
        predictions + "\n" + rows[1],
        predictions.replace("p2", "p1", 1),
        *[
            predictions.replace("0.25000000", value, 1)
            for value in ("", "NaN", "1.01000000", "1.00000000000000001", "0.25")
        ],
    ]
    for value in bad:
        with pytest.raises(Problem):
            clock_project.evaluate(value.encode())


def test_example_reproduces_original_three_programs_and_stress_scenarios(tmp_path):
    output = clock_reproduce.run(tmp_path, with_stress=True)
    assert output["differences"] == [0] * 4
    assert output["primary"]["decision"] == "advance"
    assert output["primary"]["d"] == pytest.approx(0.0306176354)
    assert output["post_hoc"]["same_mechanism"]["decision"] == "advance"
    assert output["post_hoc"]["no_metabolic_effect"]["decision"] == "stop"
    calibration = output["post_hoc"]["primary_calibration"]
    assert calibration["better"] == 554 and calibration["worse"] == 246
    bands = calibration["quintiles"]
    assert [b["n"] for b in bands] == [160] * 5
    assert [b["events"] for b in bands] == [6, 14, 33, 58, 100]
    assert sum(b["d"] for b in bands) / 5 == pytest.approx(output["primary"]["d"])
    assert bands[-1]["predicted"] > bands[-1]["observed"]
    assert not list((tmp_path / "clock" / "inputs").glob("*盲评*"))
    assert not list((tmp_path / "review" / "inputs").glob("*development*"))
    with pytest.raises(Problem, match="不一致"):
        clock_reproduce.verify("clock.py", b"modified")
