"""反方新问题、构造性反例、额外材料隔离和再规划。"""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import inquiry
from fixtures import example
from workflow import Conflict, Study


def trial(key):
    with Study(key if type(key) is dict else example(key)) as s:
        return s.with_critic()


def submitted():
    return json.loads((Path(__file__).parent / "examples/inquiry.json").read_text("utf8"))


class NewQuestion(unittest.TestCase):
    def test_same_initial_evidence_and_critic(self):
        a = trial("main")
        b = trial("offset")
        self.assertEqual(
            [e["report"] for e in a["events"][:7]], [e["report"] for e in b["events"][:7]]
        )
        self.assertEqual(a["events"][7], b["events"][7])
        self.assertEqual(a["events"][7]["brief"]["rounds"], 7)
        self.assertNotEqual(a["brief"]["next"], b["brief"]["next"])

    def test_scope_and_effect(self):
        r = trial("main")
        self.assertEqual(r["events"][-1]["report"]["detail"], {"甲": 0, "乙": 0})
        self.assertEqual(r["brief"]["rounds"], 8)
        self.assertEqual(r["brief"]["remaining"], 0)
        self.assertEqual(r["state"]["h"]["C"]["status"], "不可判定")
        self.assertTrue(r["state"]["done"]["probe_new"]["report"]["stable"])

    def test_offset(self):
        r = trial("offset")
        self.assertEqual(r["events"][-1]["report"]["detail"], {"甲": -3, "乙": 1})
        self.assertEqual(r["state"]["h"]["Q1"]["basis"], ["E04", "E06", "E07", "E08"])
        self.assertEqual(r["state"]["h"]["Q1"]["version"], 2)
        self.assertEqual(r["state"]["h"]["M"]["status"], "与观察相容")
        self.assertIn("条件", r["brief"]["next"])

    def test_no_early_leak(self):
        with Study(example()) as s:
            s.run(6)
            with self.assertRaises(ValueError):
                inquiry.context(s.read()[1], s.spec["policy"])
            s.run()
            view = inquiry.context(s.read()[1], s.spec["policy"])
            self.assertEqual(set(view), {"parent", "basis", "labels", "counts", "tolerance"})
            self.assertEqual(view["counts"], {"甲": 3, "乙": 9})

    def test_read_only_critic_without_access(self):
        for key in (
            "loss",
            "stable",
            "keyless",
            "conflict",
            "paused",
            "new_source",
            "blind",
            "awaiting",
            "limited",
        ):
            with self.subTest(key=key), Study(example(key)) as s:
                self.assertEqual(s.run(), s.with_critic())
                self.assertNotIn("inquiry", s.read()[1])

    def test_accept_then_pause(self):
        with Study(example()) as s:
            s.run()
            s.step(new_question=submitted())
            s.step(choice="pause-transfer", note="不得再使用外批")
            self.assertIsNone(s.step())
            self.assertEqual(s.run()["brief"]["remaining"], 1)
            s.step(choice="resume-transfer", note="恢复")
            self.assertEqual(s.run()["brief"]["remaining"], 0)

    def test_idempotent(self):
        with Study(example()) as s:
            s.run()
            ack = s.step(8, "q", new_question=submitted())
            self.assertEqual(ack, s.step(8, "q", new_question=submitted()))
            r = s.with_critic()
            self.assertEqual(r, s.with_critic())
            self.assertEqual(r["seq"], 10)
            with self.assertRaises(ValueError):
                s.step(new_question=submitted())

    def test_resumed_state(self):
        with tempfile.TemporaryDirectory() as t:
            db = Path(t) / "db"
            with Study(example("offset"), db) as s:
                s.run()
                s.step(new_question=submitted())
                self.assertEqual(s.read()[1]["count"], 7)
            with Study(path=db) as s:
                self.assertTrue(s.run()["events"][-1]["report"]["offset"])
                self.assertEqual(s.read()[1]["count"], 8)
                self.assertEqual(
                    s.db.execute("SELECT COUNT(*) FROM versions WHERE h='Q1'").fetchone()[0], 2
                )

    def test_no_quota(self):
        spec = example()
        spec["policy"]["budget"] = 9
        r = trial(spec)
        self.assertEqual(r["brief"]["rounds"], 7)
        self.assertEqual(r["state"]["h"]["Q1"]["status"], "探索性待查")
        self.assertIn("余量不足", r["brief"]["reason"])

    def test_invalid_proposals(self):
        with Study(example()) as s:
            before = s.run()
            a, b, c, d, e = (submitted() for _ in range(5))
            a["hypotheses"][1]["changes"]["乙"] = -2
            b["hypotheses"][1]["changes"]["新"] = 0
            c["hypotheses"][1]["changes"]["甲"] = True
            d["hypotheses"].append(deepcopy(d["hypotheses"][0]))
            e["hypotheses"] = e["hypotheses"][1:]
            for req in (
                a,
                b,
                c,
                d,
                e,
                {**submitted(), "cost": 0},
                {**submitted(), "tool": "other"},
                {**submitted(), "parent": "M.1"},
                {**submitted(), "basis": ["E01"]},
            ):
                with self.assertRaises(ValueError):
                    s.step(new_question=req)
                self.assertEqual(s.report(), before)

    def test_incomplete_world_set(self):
        with Study(example("offset")) as s:
            s.run()
            q = submitted()
            q["hypotheses"] = q["hypotheses"][:2]
            s.step(new_question=q)
            r = s.run()
            self.assertEqual(r["events"][-1]["report"]["patterns"], [])
            self.assertIn("现有解释不足", r["state"]["h"]["Q1"]["status"])
            self.assertIn("重新列出", r["brief"]["next"])

    def test_no_unauthorized_read(self):
        with Study(example()) as s:
            s.run()
            s.step(choice="pause-transfer", note="暂缓")
            with self.assertRaises(ValueError):
                s.step(new_question=submitted())
            self.assertNotIn("inquiry", s.read()[1])

    def test_independent_label_generation(self):
        spec = example("offset")
        for i in spec["local"] + spec["outside"]:
            i["origin"] = {"甲": "x", "乙": "y"}[i["origin"]]
        r = trial(spec)
        self.assertEqual(r["events"][-1]["report"]["detail"], {"x": -3, "y": 1})
        self.assertNotIn("甲", str(r["events"][-1]["inquiry"]["request"]["hypotheses"]))

    def test_different_weights_and_more_sources(self):
        for weights in [
            {"north": 2, "west": 5, "east": 1},
            {"甲": 3, "乙": 6, "丙": 4, "丁": 9, "戊": 10},
        ]:
            packet = {
                "parent": "M.9",
                "basis": ["one", "two", "three"],
                "labels": sorted(weights),
                "counts": weights,
                "tolerance": 0.5,
            }
            req = inquiry.critic(packet)
            plan = inquiry.compile_request(packet, req)
            self.assertEqual(len(plan["choices"]), 2 ** len(weights) - 1)
            self.assertEqual(plan["choices"][0]["worst_kept"], 1)
            self.assertTrue(
                all(
                    sum(d["changes"][g] * w for g, w in weights.items()) == 0
                    for d in req["hypotheses"]
                )
            )

    def test_separate_commands(self):
        with Study(example()) as s:
            s.run()
            with self.assertRaises(Conflict):
                s.step(new_question=submitted(), choice="stop", note="不要合并")
            self.assertEqual(s.read()[0], 8)

    def test_no_misleading_stable_wording(self):
        with Study(example("offset")) as s:
            r = s.with_critic()
            self.assertEqual(r["events"][-1]["inquiry"]["choices"][0]["worst_kept"], 1)
            self.assertNotIn("批准", r["brief"]["action"])
            self.assertTrue(s.verify())


if __name__ == "__main__":
    unittest.main()
