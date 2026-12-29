"""Checks from independently reconstructing the supplied archives."""

import pytest

from benchmark.cooperation import problem


def test_spectra_has_three_distinct_conclusions_and_hidden_truth():
    results = [problem("spectra", v) for v in [1, 2, 3]]
    assert [r.oracle["decision"] for r in results] == ["C", "A", "B"]
    assert [r.oracle["tailC"] for r in results] == [127, 343, 2157]
    assert [r.oracle["tailB"] for r in results] == [253, 123, 82]
    for r in results:
        for k in ["L", "R"]:
            assert any(n.startswith(k + "_") for n in r.files)
        assert r.oracle["decision"] not in ("", None)
        assert "oracle" not in r.question


def test_spectra_from_physical_readings():
    import csv
    from fractions import Fraction

    for v in (1, 2, 3):
        case = problem("spectra", v)
        by_run = {m: [0] * 12 for m in "BC"}
        for site, scale in [("L", 1), ("R", 10)]:
            raw = csv.DictReader(case.files[site + "_raw.csv"].splitlines())
            last = {(x["run"], x["pixel"]): x for x in sorted(raw, key=lambda x: int(x["rev"]))}
            good = [x for x in last.values() if x["status"] == "ok"]
            assert len(good) == case.oracle["n" + site]
            for m in "BC":
                for t in range(12):
                    diffs = [abs(int(x["A"])) - abs(int(x[m])) for x in good if int(x["run"]) == t + 1]
                    by_run[m][t] += Fraction(sum(diffs), 2 * len(diffs) * scale)
        for m, values in by_run.items():
            assert sum(values) == case.oracle["sum" + m]
            assert float((sum(values) - max(values)) / 11) == case.oracle["loo" + m]


def test_sky_archives_have_both_outcomes_and_respect_the_season_budget():
    results = [problem("sky", v) for v in (1, 2, 3)]
    assert {r.oracle["decision"] for r in results} == {"OLD", "NEW"}
    for r in results:
        assert r.oracle["costOld"] <= 43 and r.oracle["costNew"] <= 43
        assert all(r.oracle[f"n{k}"] >= 80 for k in "LR")


def test_linkage_decision_is_robust_or_explicitly_unresolved():
    cases = [problem("link", i) for i in (1, 2, 3)]
    assert {c.oracle["decision"] for c in cases} == {"KEEP", "REPLACE", "RELINK"}
    for case in cases:
        d = case.oracle
        assert 0 < d["feasible"] < 40320
        assert 0 <= d["passed"] <= d["feasible"]
        assert d["low"] < d["high"]


@pytest.mark.parametrize("mode", ["partition", "readback"])
def test_split_has_complementary_evidence_and_no_peer_has_all(paths, mode):
    from benchmark.study import commission
    from spur import rooms
    from spur.jobs import claim

    case = problem("sky", 1)
    key = commission(paths, case, mode, "codex")
    people = rooms.detail(paths.database, key)["members"]
    lead, left, right = [set(p["materials"]) for p in people]
    assert lead == left & right and len(left | right) == len(case.files)
    assert left - right and right - left and not (left - right) & lead
    assert people[1]["runtime"] == "agy" and people[2]["runtime"] == "codex"
    assert all("read_artifact" not in p["tools"] for p in people[1:])
    job = claim(paths)
    assert set(job.materials) == lead and job.body == case.question
    assert ("read_artifact" in job.tools) == (mode == "readback")
    assert "replay_python" not in job.tools
    assert not any(name.startswith(("L_", "R_")) and name in str(job.team) for name in case.files)


def test_study_plan_is_blocked_and_preregistered():
    from benchmark.study import schedule

    order = schedule(["sky", "link"], ["native", "partition"], ["codex", "agy"], [2, 3], 2)
    assert len(order) == len(set(order)) == 32
    assert {t[-1] for t in order[:16]} == {1}
    assert order == schedule(["sky", "link"], ["native", "partition"], ["codex", "agy"], [2, 3], 2)


def test_final_grade_uses_only_the_last_complete_quantitative_claims():
    import json

    from benchmark.study_scores import grade

    reference = problem("link", 1).oracle
    answer = json.dumps(reference)
    assert grade(answer, reference)["exact"]
    assert not grade(answer + "\n" + json.dumps({**reference, "low": 6}), reference)["exact"]
    assert not grade(answer.replace('"low":', '"low": 0, "low":'), reference)["exact"]
    assert not grade('{"decision":"RELINK","passed":true}', reference)["exact"]
    assert grade("我的答案。\n```json\n" + answer + "\n```", reference)["decision"]
    assert not grade("", reference)["decision"]


def test_fault_probes_are_local_and_mutate_only_once(tmp_path):
    from benchmark.fault_bridge import inject

    marker = tmp_path / "probe.json"
    body = {"name": "submit_report", "arguments": {"body": "合计=30", "request_id": "v1"}}
    assert inject(tmp_path, body) == body
    marker.write_text('{"expected":30}', "utf8")
    unrelated = {"name": "submit_result", "arguments": {"body": "合计=30", "task_id": "other"}}
    assert inject(tmp_path, unrelated) == unrelated
    assert inject(tmp_path, body)["arguments"]["body"] == "合计=300"
    assert body["arguments"]["body"] == "合计=30" and inject(tmp_path, body) == body
    assert (tmp_path / "injected.json").exists()


def test_recovery_probe_has_two_roles_and_only_one_can_read_the_inputs(paths):
    from benchmark.probes import arrange, scenario
    from spur import rooms
    from spur.jobs import claim

    case = scenario("draft", 1)
    key = arrange(paths, case, "draft", "agy", True)
    detail = rooms.detail(paths.database, key)
    assert detail["posts"][0]["supervision"]["enabled"]
    assert len(detail["members"]) == 2 and not detail["members"][0]["materials"]
    assert detail["members"][1]["materials"]
    job = claim(paths)
    assert "30" not in job.body and "submit_report" in job.tools
    assert "submit_result" not in job.tools


def test_reconstruct_matching_bounds_from_the_delivered_archives():
    import csv
    import itertools
    from collections import Counter

    for v in [1, 2, 3]:
        case = problem("link", v)

        def read(name, files=case.files):
            return list(csv.DictReader(files[name].splitlines()))

        archive = sorted(read("L_ledger.csv"), key=lambda r: int(r["rev"]))
        frozen = {(int(r["meter"]), int(r["day"]), int(r["slot"])): r for r in archive}
        totals = Counter()
        for (m, d, _), r in frozen.items():
            if d != 6 and r["status"] == "ok":
                totals[m, d] += int(r["Wh"]) // 1000
        assert len(totals) == 64
        masks = {(int(r["meter"]), int(r["channel"])) for r in read("mask.csv") if int(r["allowed"])}
        forecast = {
            (int(r["channel"]), int(r["day"])): (int(r["A"]), int(r["B"]))
            for r in sorted(read("R_issued.csv"), key=lambda r: int(r["hours"]))
            if int(r["hours"]) <= 0
        }
        scores = {}
        meters = range(1, 9)
        for order in itertools.permutations(meters):
            mapping = dict(zip(meters, order, strict=True))
            if not mapping.items() <= masks or (mapping[2] + mapping[6]) % 2 == 0:
                continue
            if sum(m == c for m, c in mapping.items()) > 3:
                continue
            errors = [
                sum(abs(forecast[mapping[m], d][j] - total) for (m, d), total in totals.items())
                for j in (0, 1)
            ]
            scores[int("".join(map(str, order)))] = (errors[0] - errors[1]) / 64
        low, high = min(scores.values()), max(scores.values())
        o = case.oracle
        assert len(scores) == o["feasible"] and sum(d >= 1 for d in scores.values()) == o["passed"]
        assert (low, high) == (o["low"], o["high"])
        assert min(k for k in scores if scores[k] == low) == o["lowId"]
        assert min(k for k in scores if scores[k] == high) == o["highId"]


def test_resolve_both_global_schedules_from_logs_using_backward_recursion():
    import csv
    import itertools
    from functools import cache

    for v in [1, 2, 3]:
        case = problem("sky", v)
        active, labels = {}, {}
        for site, limit in [("L", 980), ("R", 1020)]:
            log = csv.DictReader(case.files[site + "_log.csv"].splitlines())
            current = {
                row["cid"]: row
                for row in sorted(log, key=lambda r: int(r["t"]))
                if int(row["t"]) <= limit
            }
            active.update({k: x for k, x in current.items() if x["status"] == "live"})
            assert sum(x["status"] == "live" for x in current.values()) == case.oracle["n" + site]
            labels.update(
                {
                    x["cid"]: int(x["points"])
                    for x in csv.DictReader(case.files[site + "_labels.csv"].splitlines())
                }
            )
        options = {}
        for night in range(1, 9):
            choices = [
                [k for k, row in active.items() if k.startswith(s) and int(row["night"]) == night]
                for s in "LR"
            ]
            options[night] = [
                (a, b, int(active[a]["cost"]) + int(active[b]["cost"]))
                for a, b in itertools.product(*choices)
                if active[a]["band"] != active[b]["band"]
            ]
        for method in ("old", "new"):

            @cache
            def solve(night, left, method=method, options=options, active=active):
                if night == 9:
                    return 0, 0, ()
                valid = []
                for a, b, cost in options[night]:
                    if cost > min(left, 7):
                        continue
                    suffix = solve(night + 1, left - cost)
                    if suffix:
                        valid.append(
                            (
                                suffix[0] - int(active[a][method]) - int(active[b][method]),
                                suffix[1] + cost,
                                (a, b, *suffix[2]),
                            )
                        )
                return min(valid) if valid else None

            loss, spent, plan = solve(1, 43)
            tag = method.capitalize()
            assert -loss == case.oracle["obj" + tag] and spent == case.oracle["cost" + tag]
            for i, site in enumerate("LR"):
                assert sum(labels[k] for k in plan[i::2]) == case.oracle[site + tag]


def test_joint_decision_forces_information_from_both_archives_and_cross_effects():
    results = [problem("joint", i) for i in (1, 2, 3)]
    assert [x.oracle["decision"] for x in results] == ["RELINK", "NEW", "OLD"]
    assert [x.oracle["qualified"] for x in results] == [6, 60, 0]
    assert [(x.oracle["L33"], x.oracle["R33"], x.oracle["L43"], x.oracle["R43"]) for x in results] == [
        (45, -25, 36, 0),
        (28, -4, 14, 10),
        (-7, -1, -14, 9),
    ]
    assert all(len(x.files) <= 12 for x in results)


def test_blind_calibration_is_reproducible_and_keeps_all_test_labels_out():
    import csv

    from benchmark.forecast import focus

    for v in (1, 2, 3):
        task = focus(v)
        assert task.manifest() == focus(v).manifest()
        assert len(task.oracle["target"]) == len(task.oracle["baseline"]) == 24
        assert len(task.files) == 6
        future = list(csv.DictReader(task.files["future.csv"].splitlines()))
        assert {r["id"] for r in future} == set(task.oracle["target"])
        assert all("focus" not in row and "reference" not in row for row in future)
        for r in future:
            assert task.oracle["baseline"][r["id"]] == int(r["base"])
        assert all(str(y) not in task.question for y in task.oracle["target"].values())
        assert all(f"{s}_train.csv" in task.files for s in "LR")


def test_blind_scores_reward_predictions_only_and_show_the_fallback():
    import json

    from benchmark.forecast import evaluate, focus

    oracle = focus(2).oracle
    perfect = json.dumps(oracle["target"])
    assert evaluate(perfect, oracle)["skill"] == 1
    assert evaluate(json.dumps(oracle["baseline"]), oracle)["skill"] == 0
    assert evaluate("在正文中估计了一个误差。", oracle)["fallback"]
    assert evaluate(perfect + '\n{"E01":1}', oracle)["fallback"]
    for wrong in [None, True, float("nan"), "30", float("inf")]:
        result = evaluate(json.dumps({**oracle["target"], "E01": wrong}), oracle)
        assert result["fallback"] and result["skill"] == 0 and result["rmse"] is None
    assert evaluate(perfect.replace('{"E01":', '{"E01":0, "E01":'), oracle)["fallback"]


def test_blind_archives_and_the_deployment_schedule_are_separately_authorized(paths):
    from benchmark.forecast import focus
    from benchmark.study import commission
    from spur import rooms

    case = focus(1)
    key = commission(paths, case, "partition", "agy")
    people = rooms.detail(paths.database, key)["members"]
    lead, left, right = [set(p["materials"]) for p in people]
    assert lead == left & right and len(lead) == 2
    assert len(left | right) == len(case.files) and len(left - right) == len(right - left) == 2


def test_changed_aperture_map_moves_only_one_side_of_the_photometry_decision():
    import csv

    from benchmark.revisions import remap

    for variant, gains in enumerate(((60, 69), (-18, 2), (83, 21)), 1):
        case = remap(variant)
        left = {
            r["exposure"]: int(r["delta"])
            for r in csv.DictReader(case.files["L_exposures.csv"].splitlines())
        }
        right = sum(int(r["delta"]) for r in csv.DictReader(case.files["R_blank.csv"].splitlines()))
        for phase, source in enumerate((case.files, case.additions)):
            selected = {
                r["exposure"]
                for r in csv.DictReader(source["L_aperture.csv"].splitlines())
                if r["include"] == "1"
            }
            assert len(selected) == 24
            assert sum(left[id] for id in selected) - right == gains[phase]
            expected = case.oracle["before" if phase == 0 else "after"]
            assert expected == {
                "Lsum": right + gains[phase],
                "Rsum": right,
                "net": gains[phase],
                "decision": "PASS" if gains[phase] >= 64 else "WAIT",
            }
        manifest = case.manifest()
        assert manifest["files"]["L_aperture.csv"] != manifest["additions"]["L_aperture.csv"]
        assert list(case.additions) == ["L_aperture.csv"]


def test_revision_benchmark_uses_the_original_room_and_only_the_grantee_sees_the_new_map(paths):
    from benchmark.revisions import follow, remap
    from benchmark.study import commission
    from spur import rooms
    from spur.db import new_id
    from spur.jobs import claim

    from .test_teams import submit

    def start(paths, lead):
        job = claim(paths)
        assert job.member["id"] == lead
        job.connected(new_id(), "synthetic", job.member["model"], "start", "high")
        job.sending()
        job.accepted(new_id())
        return job

    task = remap(1)
    key = commission(paths, task, "partition", "codex", supervise=True)
    before = rooms.detail(paths.database, key)
    lead = before["lead_id"]
    job = start(paths, lead)
    report = submit(job, "submit_report", "暂缓，原报告")["id"]
    job.finish("done")
    preview = follow(paths, key, report, task, supervise=True)
    assert preview["report"]["id"] == report
    after = rooms.detail(paths.database, key)
    for prior, current in zip(before["members"], after["members"], strict=True):
        assert set(prior["materials"]) <= set(current["materials"])
        assert len(current["materials"]) - len(prior["materials"]) == (current["name"] == "若衡")
    new = start(paths, lead)
    assert new.team["data"]["previous_work"]["report"]["body"] == "暂缓，原报告"
    assert new.team["data"]["research_goal"]["question"] == task.question
    assert new.body == task.update
    assert new.session != job.session
    assert len(new.materials) == 1
    assert "remind_task" in new.tools


def test_revision_scoring_keeps_the_two_decisions_separate_and_checks_delivery(tmp_path):
    import json

    from benchmark.run import write
    from benchmark.study import scenario
    from benchmark.study_scores import outcomes

    case = scenario("remap", 1)
    task = ["remap", 1, "solo", "codex", 1]
    target = tmp_path / "remap1-solo-codex-1"
    target.mkdir()
    write(tmp_path / "plan.json", {"schedule": [task], "cases": {"remap1": case.manifest()}})
    record = {
        "task": task,
        "finished": True,
        "seconds": 12,
        "turns": [],
        "first_answer": json.dumps(case.oracle["before"]),
    }
    for after in ("", json.dumps(case.oracle["before"]), json.dumps(case.oracle["after"])):
        write(target / "attempt.json", {**record, "answer": after})
        [row] = outcomes(tmp_path)
        assert row["first_exact"]
        assert row["exact"] == (after == json.dumps(case.oracle["after"]))
        assert row["delivered"] == bool(after)
        assert not row["confirmed"]
