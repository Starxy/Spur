"""Run the published entry point with an isolated standard library."""

import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

BUNDLE = Path(sys.argv.pop())
SOURCE = Path("outputs/lineage.json")


def run(records):
    SOURCE.write_text(json.dumps(records), encoding="utf-8-sig")
    out = io.StringIO()
    with redirect_stdout(out):
        runpy.run_path(str(BUNDLE / "scripts" / "overlap.py"), run_name="__main__")
    return json.loads(out.getvalue())


class Overlap(unittest.TestCase):
    def test_template(self):
        rows = json.loads((BUNDLE / "assets" / SOURCE.name).read_text("utf-8"))
        result = run(rows)
        self.assertEqual(result["unresolved"], ["综述丙"])
        self.assertEqual(result["shared"][0]["records"], ["论文甲", "索引乙"])

    def test_partial_overlap_is_not_transitive(self):
        result = run(
            [
                {"id": "A", "use": "生成", "roots": ["x", "x", "z"]},
                {"id": "B", "use": "复核", "roots": ["x", " y "]},
                {"id": "C", "use": "复核", "roots": ["y"]},
                {"id": "D", "use": "评价", "roots": []},
            ]
        )
        self.assertEqual(
            result["shared"],
            [
                {"root": "x", "records": ["A", "B"], "uses": sorted(["生成", "复核"])},
                {"root": "y", "records": ["B", "C"], "uses": ["复核"]},
            ],
        )
        self.assertEqual(result["unresolved"], ["D"])

    def test_bad_rows(self):
        x = {"id": "A", "use": "生成", "roots": ["x"]}
        for bad in [
            [],
            {},
            [0],
            [x, {**x, "id": " A"}],
            [{**x, "use": ""}],
            [{**x, "roots": [""]}],
            [{**x, "roots": "x"}],
            [{**x, "roots": [None]}],
        ]:
            with self.subTest(data=bad), self.assertRaises(SystemExit):
                run(bad)


if __name__ == "__main__":
    unittest.main()
