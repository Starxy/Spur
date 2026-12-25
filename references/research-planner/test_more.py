"""联合分支及输入约束。"""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import example
from test_research import compute, pp, valid
from workflow import Conflict, Study, validate_proposal


class Combined(unittest.TestCase):
    def test_blocked_control_does_not_hide_adverse_result(self):
        r = compute("no_control")
        self.assertEqual(r["brief"]["action"], "建议暂缓扩大")
        self.assertIn("结构对照", r["brief"]["reason"])
        self.assertEqual(r["brief"]["pending"][0]["id"], "control")

    def test_duplicated_citations(self):
        p = valid()
        p["uses"].append("E01")
        with self.assertRaises(Conflict):
            validate_proposal(pp(), p)

    def test_many_workers(self):
        with TemporaryDirectory() as d:
            db = Path(d) / "run.db"
            with Study(example(), db) as s:
                s.run(2)

            def work(i):
                try:
                    with Study(path=db) as s:
                        s.step(expected=3, request=f"r{i}")
                    return 1
                except Conflict as e:
                    if str(e) not in ("版本过期", "计划已变化，请重新读取"):
                        raise
                    return 0

            with ThreadPoolExecutor(max_workers=6) as pool:
                self.assertEqual(sum(pool.map(work, range(12))), 1)
            with Study(path=db) as s:
                self.assertEqual(s.read()[1]["spent"], 2)

    def test_paused_supply(self):
        with Study(example("awaiting")) as s:
            s.run()
            s.step(choice="pause-transfer", note="暂停")
            with self.assertRaises(Conflict):
                s.step(supply_rows=example()["outside"])
            s.step(choice="resume-transfer", note="恢复")
            s.step(supply_rows=example()["outside"])
            self.assertEqual(s.run()["brief"]["rounds"], 7)

    def test_nearly_same_group(self):
        spec = example("conflict")
        for r in spec["outside"]:
            if r["origin"] == "乙":
                r["full"] = r["observed"] + 8
        r = compute(spec)
        self.assertEqual(r["state"]["done"]["contrast"]["report"]["shapes"], [["甲"]])

    def test_case_frozen(self):
        x = example()
        with Study(x) as s:
            x["local"][0]["simple"] = 100
            self.assertEqual(s.run(), compute("main"))
