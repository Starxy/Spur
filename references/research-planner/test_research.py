"""测试读者可复现的行为，不调用网络、真实研究数据、模型或外部队列。"""

import random
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from challenges import competition
from fixtures import MENU, example
from workflow import (
    Conflict,
    Study,
    dispatch_input,
    execute,
    proposal_packet,
    sources,
    validate_proposal,
)


def compute(what="main", steps=None):
    with Study(example(what) if type(what) is str else what) as lab:
        return lab.run(steps)


def done(r):
    return r["state"]["done"]


def h(r, k):
    return r["state"]["h"][k]


def steps(r):
    return [x["task"] for x in r["events"] if x["kind"] == "probe"]


def first(r, k):
    return next(x for x in r["events"] if x.get("task") == k)


def pp(spec=None):
    spec = spec or example()
    return proposal_packet(compute(spec, 3)["state"], spec["policy"])


def valid():
    return {
        "candidate": "slices",
        "version": 3,
        "uses": ["E01", "E02", "E03"],
        "alternative": "总体改善可能依赖来源构成",
        "if_positive": "若各来源都改善，继续条件对照",
        "if_negative": "若方向相反，新增构成解释",
        "if_unknown": "缺少来源时保留总体结果并请求信息",
    }


class Research(unittest.TestCase):
    def test_main_sequence(self):
        r = compute()
        self.assertEqual(
            steps(r), ["prior", "review_scope", "compare", "slices", "control", "external", "mix"]
        )
        self.assertEqual((r["brief"]["rounds"], r["brief"]["remaining"]), (7, 1))
        self.assertEqual(h(r, "P")["version"], 4)
        self.assertEqual(h(r, "M")["basis"], ["E04", "E07"])
        self.assertEqual(h(r, "C")["status"], "不可判定")

    def test_counts_and_means(self):
        r = compute()
        self.assertEqual(first(r, "compare")["report"]["mae"], {"full": 4, "weak": 10, "simple": 6})
        self.assertEqual(first(r, "compare")["report"]["wins_ties_losses"]["simple"], [8, 0, 4])
        self.assertAlmostEqual(first(r, "control")["report"]["delta"]["neutral"], 1 / 3, places=6)
        self.assertEqual(first(r, "external")["report"]["counts"], {"甲": 3, "乙": 9})

    def test_reverse_composition(self):
        x = first(compute(), "mix")["report"]
        self.assertEqual((x["expected"], x["observed"], x["residual"]), (-0.5, -0.5, 0))

    def test_stable(self):
        r = compute("stable")
        self.assertNotIn("mix", done(r))
        self.assertNotIn("M", r["state"]["h"])
        self.assertEqual(r["brief"]["action"], "可提请独立验证")
        self.assertEqual(first(r, "external")["report"]["overall"]["delta"]["simple"], 3.25)
        self.assertEqual(h(r, "C")["status"], "不可判定")
        self.assertFalse(r["state"]["pi"])

    def test_only_beats_weak(self):
        r = compute("loss")
        self.assertEqual(first(r, "compare")["report"]["delta"], {"weak": 2, "simple": -2})
        self.assertNotIn("external", done(r))
        self.assertEqual(r["brief"]["rounds"], 3)

    def test_all_cases_deterministic(self):
        for case in MENU:
            with self.subTest(case=case):
                self.assertEqual(compute(case), compute(case))

    def test_data_not_filename(self):
        a = example("stable")
        b = example("loss")
        b["local"] = a["local"]
        b["outside"] = a["outside"]
        self.assertEqual(compute(a), compute(b))

    def test_no_future_inputs_in_action(self):
        a = example()
        b = example()
        b["outside"] = example("stable")["outside"]
        self.assertEqual(compute(a, 5)["events"], compute(b, 5)["events"])
        self.assertNotEqual(
            first(compute(a), "external")["fact"], first(compute(b), "external")["fact"]
        )

    def test_new_action_after_observation(self):
        r = compute()
        self.assertNotIn("mix", {x["id"] for x in r["plan"]})
        self.assertNotIn("M", first(r, "compare")["hypotheses"])
        self.assertIn("M", first(r, "slices")["hypotheses"])
        self.assertEqual(first(r, "external")["brief"]["next_id"], "mix")

    def test_candidates_have_reasons(self):
        for c in MENU:
            r = compute(c)
            for b in r["events"]:
                self.assertTrue(all(x["rank_reason"] for x in b["before"]))
                self.assertTrue(b["opposing"] and b["change"] and b["review"])
                self.assertTrue(b["changes"] or not b["ref"])

    def test_refused_hypothesis_alias(self):
        with Study(example()) as q:
            with self.assertRaises(Conflict):
                q.step(actor_override=("a", "a ", "b"))
            self.assertEqual(q.read()[0], 1)

    def test_blind_recomputation_conflict(self):
        def wrong(k, packet, second):
            x = execute(k, packet, second)
            x["delta"]["simple"] = -20
            return x

        with Study(example()) as q:
            q.run(2)
            y = q.step(verify_fn=wrong)
            self.assertEqual(y["outcome"], "review_conflict")
            self.assertFalse(q.step())
            r = q.run()
            self.assertNotIn("compare", done(r))
            self.assertEqual(r["brief"]["rounds"], 2)
            self.assertEqual(r["state"]["spent"], 2)
            self.assertIn("复审", r["brief"]["action"])

    def test_source_table_is_not_fulltext(self):
        with Study(example(), cards=[a for a in sources() if a["tag"] != "prior_prediction"]) as q:
            self.assertEqual(h(q.run(1), "N")["status"], "未核实")

    def test_threshold_equal(self):
        x = example()
        x["policy"]["threshold"] = 2
        self.assertIn("external", done(compute(x)))

    def test_higher_threshold(self):
        x = example()
        x["policy"]["threshold"] = 2.1
        r = compute(x)
        self.assertNotIn("external", done(r))
        self.assertIn("未达", h(r, "P")["status"])

    def test_order_invariance(self):
        for seed in range(6):
            x = example()
            random.Random(seed).shuffle(x["local"])
            r = compute(x)
            self.assertEqual(done(r)["mix"]["report"]["residual"], 0)

    def test_zero_gain_does_not_pass(self):
        x = example()
        for row in x["local"]:
            row["full"] = row["simple"]
        self.assertFalse(compute(x)["state"]["flags"]["pass_local"])

    def test_unknown_source(self):
        r = compute("new_source")
        self.assertEqual(h(r, "M")["status"], "不可估")
        self.assertNotIn("contrast", done(r))

    def test_no_label_leak(self):
        x = example()
        self.assertNotIn("outside", dispatch_input("slices", x, sources()))
        self.assertNotIn("neutral", dispatch_input("compare", x, sources())["local"][0])
        self.assertNotIn("local", dispatch_input("prior", x, sources()))

    def test_conflict_generates_contest(self):
        r = compute("conflict")
        e = first(r, "contrast")
        self.assertEqual([b["gain"] for b in e["contest"]], [2, 1, 1, 0])
        self.assertEqual(e["report"]["detail"], {"甲": -5, "乙": -2})
        self.assertEqual(len(e["report"]["shapes"]), 1)
        self.assertEqual(r["brief"]["remaining"], 0)

    def test_proposal_after_shift(self):
        a = compute("conflict", 7)
        self.assertTrue(competition(a["state"]))
        self.assertFalse(competition(compute("main")["state"]))
        self.assertNotIn("groups", first(a, "external")["report"])

    def test_restricted_offer(self):
        x = example("conflict")
        x["bids"] = [{"tool": "drop_pattern", "groups": ["甲"], "proposer": "演示反方"}]
        r = compute(x)
        self.assertEqual(len(first(r, "contrast")["report"]["shapes"]), 2)

    def test_no_power(self):
        x = example("conflict")
        x["bids"] = [{"tool": "any_drop", "groups": ["甲", "乙"], "proposer": "演示反方"}]
        with self.assertRaises(Conflict):
            compute(x)

    def test_bids_no_new_tools(self):
        x = compute("conflict", 7)["state"]
        for obj in (
            {"tool": "new_tool", "groups": ["甲"], "proposer": "x"},
            {"tool": "drop_pattern", "groups": ["未知"], "proposer": "x"},
            {"tool": "drop_pattern", "groups": ["乙"], "proposer": "x", "spend": 9},
        ):
            with self.assertRaises(ValueError):
                competition(x, [obj])

    def test_scope_not_authorised(self):
        x = example()
        x["policy"]["allow_sample_diagnosis"] = False
        self.assertNotIn("mix", done(compute(x)))

    def test_scope_new_group_name(self):
        x = example("conflict")
        for r in x["local"] + x["outside"]:
            r["origin"] = {"甲": "east", "乙": "west"}[r["origin"]]
        self.assertEqual(
            first(compute(x), "contrast")["report"]["detail"], {"east": -5, "west": -2}
        )


class Guards(unittest.TestCase):
    def test_keyless(self):
        r = compute("keyless")
        self.assertEqual(1, r["brief"]["rounds"])
        self.assertEqual(0, r["state"]["spent"])
        self.assertNotIn("compare", done(r))
        self.assertIn("unit", r["brief"]["reason"])

    def test_overlap(self):
        self.assertIn("重叠", compute("overlap")["brief"]["reason"])

    def test_duplicate_key(self):
        x = example()
        x["local"][-1]["key"] = x["local"][0]["key"]
        self.assertIn("行键重复", compute(x)["brief"]["reason"])

    def test_invalid_flags(self):
        x = example()
        x["declarations"]["same_predictions_task"] = "true"
        self.assertIn("无法确认", compute(x)["brief"]["reason"])

    def test_holdout_overlap(self):
        r = compute("unpaired")
        self.assertNotIn("external", done(r))
        self.assertEqual(r["state"]["spent"], 5)

    def test_holdout_used_for_selection(self):
        x = example()
        x["declarations"]["external_not_used_for_selection"] = False
        self.assertNotIn("external", done(compute(x)))

    def test_missing_control_does_not_block_other_science(self):
        r = compute("no_control")
        self.assertNotIn("control", done(r))
        self.assertIn("mix", done(r))
        self.assertEqual(h(r, "S")["status"], "未检验")

    def test_invalid_control(self):
        x = example()
        x["declarations"]["matched_complexity"] = False
        self.assertIn("control", compute(x)["state"]["blocked"])

    def test_precommit(self):
        x = example()
        x["declarations"]["fixed_before_scores"] = False
        self.assertNotIn("compare", done(compute(x)))

    def test_invalid_numbers(self):
        for bad in (False, "1", None, 10**9):
            x = example()
            x["local"][0]["simple"] = bad
            self.assertIn("数值", compute(x)["brief"]["reason"])

    def test_invalid_policy(self):
        for k, v in [
            ("threshold", -1),
            ("max_rounds", 2),
            ("min_rounds", 1),
            ("tolerance", float("inf")),
            ("budget", True),
            ("allowed", ["new"]),
            ("metric", "other"),
        ]:
            x = example()
            x["policy"][k] = v
            with self.assertRaises(ValueError):
                compute(x)

    def test_deny_live(self):
        x = example()
        x["demo_only"] = False
        with self.assertRaises(Conflict):
            compute(x)

    def test_limit(self):
        r = compute("limited")
        self.assertEqual(r["state"]["spent"], 3)
        self.assertIn("slices", done(r))
        self.assertNotIn("control", done(r))

    def test_limits_stop(self):
        x = example()
        x["policy"]["max_rounds"] = 3
        r = compute(x)
        self.assertEqual(len(done(r)), 3)
        self.assertIn("上限", r["brief"]["reason"])

    def test_round_floor_never_filled_with_idle(self):
        x = example("loss")
        x["policy"]["min_rounds"] = 4
        r = compute(x)
        self.assertFalse(r["brief"]["enough"])
        self.assertIn("不足", r["brief"]["action"])

    def test_read_only(self):
        self.assertEqual(steps(compute("blind")), ["prior"])

    def test_no_external_tools(self):
        v = valid()
        v["command"] = "unauthorized"
        with self.assertRaises(Conflict):
            validate_proposal(pp(), v)

    def test_no_self_approval(self):
        for n in ("expand", "causal", "absent"):
            v = valid()
            v["candidate"] = n
            with self.assertRaises(Conflict):
                validate_proposal(pp(), v)

    def test_not_a_decision(self):
        self.assertTrue(validate_proposal(pp(), valid())["advisory_only"])

    def test_wrong_version(self):
        v = valid()
        v["version"] -= 1
        with self.assertRaises(Conflict):
            validate_proposal(pp(), v)

    def test_bad_refs(self):
        for uses in ([], ["E01"], ["E01", "E02", "E03", "E20"]):
            v = valid()
            v["uses"] = uses
            with self.assertRaises(Conflict):
                validate_proposal(pp(), v)

    def test_branch_equivalent(self):
        v = valid()
        v["if_positive"] = v["if_negative"]
        with self.assertRaises(Conflict):
            validate_proposal(pp(), v)

    def test_extra_conditions(self):
        x = example()
        x["policy"]["allowed"] = ["audit"]
        r = compute(x)
        self.assertEqual(steps(r), ["review_scope"])

    def test_every_allowance(self):
        for i in range(12):
            spec = example("conflict")
            spec["policy"]["budget"] = i
            r = compute(spec)
            self.assertLessEqual(r["state"]["spent"], i)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "record.db"

    def test_restart(self):
        with Study(example(), self.path) as lab:
            lab.run(4)
        with Study(path=self.path) as b:
            self.assertEqual(compute(), b.run())

    def test_no_implicit_revision(self):
        with Study(example(), self.path) as lab:
            lab.run(2)
        with self.assertRaises(Conflict):
            Study(example("loss"), self.path)

    def test_idempotent(self):
        with Study(example()) as s:
            s.run(2)
            b = s.step(expected=3, request="ask")
            self.assertEqual(b, s.step(expected=3, request="ask"))
            self.assertEqual(s.read()[0], 4)

    def test_reused_request_conflicts(self):
        with Study(example()) as s:
            s.step(expected=1, request="R")
            with self.assertRaises(Conflict):
                s.step(expected=1, request="R", choice="stop", note="arbitrary")

    def test_stale(self):
        with Study(example()) as s:
            s.step()
            with self.assertRaises(Conflict):
                s.step(expected=1, request="stale")

    def test_stop(self):
        with Study(example()) as s:
            s.run(2)
            s.step(choice="stop", note="终止本轮")
            self.assertIsNone(s.step())
            self.assertEqual(s.run()["state"]["spent"], 0)
            with self.assertRaises(Conflict):
                s.step(choice="resume-transfer", note="不能继续")

    def test_pause_local_only(self):
        with Study(example()) as s:
            s.step(choice="pause-transfer", note="只暂停外批")
            r = s.run()
            self.assertIn("control", done(r))
            self.assertNotIn("external", done(r))
            s.step(choice="resume-transfer", note="解除外批暂停")
            y = s.run()
            self.assertEqual(done(y), done(compute()))
            self.assertEqual(y["brief"]["rounds"], 7)

    def test_deny_additional_rights(self):
        with Study(example("blind")) as s:
            with self.assertRaises(Conflict):
                s.step(choice="resume-transfer", note="授权不足")
            with self.assertRaises(Conflict):
                s.step(choice="expand", note="授权不足")

    def test_abort_transaction(self):
        with Study(example()) as s:
            s.run(2)
            s.db.execute(
                "CREATE TEMP TRIGGER reject_before_receipt BEFORE INSERT ON evidence BEGIN SELECT RAISE(ABORT,'offline'); END"
            )
            with self.assertRaises(sqlite3.Error):
                s.step()
            self.assertEqual(s.read()[0], 3)
            self.assertEqual(s.read()[1]["spent"], 0)
            s.db.execute("DROP TRIGGER reject_before_receipt")
            self.assertEqual(s.run(), compute())

    def test_projection_inconsistency(self):
        with Study(example()) as s:
            s.run()
            s.db.execute("DELETE FROM edges")
            with self.assertRaises(Conflict):
                s.verify()

    def test_event_inconsistency(self):
        with Study(example(), self.path) as s:
            s.run()
            s.db.execute("UPDATE events SET body='{}' WHERE seq=2")
        with self.assertRaises((Conflict, KeyError)):
            Study(path=self.path)

    def test_change_policy_in_memory(self):
        with Study(example()) as s:
            s.spec["policy"]["budget"] += 1
            with self.assertRaises(Conflict):
                s.step()

    def test_no_duplicate_on_restart(self):
        with Study(example("awaiting"), self.path) as s:
            old = s.run()
            self.assertEqual(old["seq"], 7)
        with Study(path=self.path) as s:
            self.assertIsNone(s.step())
            self.assertEqual(old, s.report())

    def test_supplement(self):
        with Study(example("awaiting")) as s:
            old = s.run()
            seq = old["seq"]
            ack = s.step(seq, "supplement", supply_rows=example()["outside"])
            self.assertEqual(ack, s.step(seq, "supplement", supply_rows=example()["outside"]))
            new = s.run()
            self.assertEqual(new["events"][: seq - 1], old["events"])
            self.assertEqual(done(new), done(compute()))
            self.assertEqual(new["brief"]["remaining"], 1)
            with self.assertRaises(Conflict):
                s.step(supply_rows=example()["outside"])

    def test_reject_overlap_on_supplement(self):
        with Study(example("awaiting")) as s:
            old = s.run()
            with self.assertRaises(Conflict):
                s.step(supply_rows=example("unpaired")["outside"])
            self.assertEqual(old, s.report())

    def test_old_accepted_data_cannot_be_silently_replaced(self):
        with Study(example()) as s:
            s.run()
            with self.assertRaises(Conflict):
                s.step(supply_rows=example("stable")["outside"])

    def test_concurrent_request(self):
        with Study(example(), self.path) as s:
            s.run(2)

        def race(i):
            with Study(path=self.path) as s:
                return s.step(3, "one-receipt")

        with ThreadPoolExecutor(max_workers=2) as e:
            a, b = e.map(race, [0, 1])
        self.assertEqual(a, b)
        with Study(path=self.path) as s:
            self.assertEqual(s.run(0)["state"]["spent"], 2)

    def test_lineage(self):
        with Study(example()) as s:
            s.run()
            self.assertEqual(
                [
                    x[0]
                    for x in s.db.execute(
                        "SELECT ref FROM lineage WHERE h='P' AND v=4 ORDER BY ref"
                    )
                ],
                ["E02", "E03", "E04"],
            )
            self.assertEqual(s.db.execute("SELECT COUNT(*) FROM opinions").fetchone()[0], 7)


if __name__ == "__main__":
    unittest.main()
