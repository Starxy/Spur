"""Run the published entry point with an isolated standard library."""

import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

BUNDLE = Path(sys.argv.pop())
SOURCE = Path("outputs/predictions.json")


def run(rows):
    SOURCE.write_text(json.dumps(rows), encoding="utf-8-sig")
    out = io.StringIO()
    with redirect_stdout(out):
        runpy.run_path(str(BUNDLE / "scripts" / "compare.py"), run_name="__main__")
    return json.loads(out.getvalue())


class Predictions(unittest.TestCase):
    def test_template(self):
        rows = json.loads((BUNDLE / "assets" / SOURCE.name).read_text("utf-8"))
        (result,) = run(rows)
        self.assertEqual(result["different"], [rows[0]["condition"]])
        self.assertEqual(result["same"], [rows[1]["condition"]])

    def test_unknown_does_not_discriminate(self):
        rows = [
            {"condition": "X", "predictions": {"A": "降低", "B": "未知", "C": "不变"}},
            {"condition": "Y", "predictions": {"B": "升高", "A": "升高", "C": "降低"}},
        ]
        ab, ac, bc = run(rows)
        self.assertEqual(ab, {"pair": ["A", "B"], "same": ["Y"], "unknown": ["X"], "different": []})
        self.assertEqual(ac["different"], ["X", "Y"])
        self.assertEqual(bc["different"], ["Y"])
        self.assertEqual(bc["unknown"], ["X"])

    def test_not_comparable(self):
        x = {"condition": "X", "predictions": {"A": "不变", "B": "降低"}}
        for bad in [
            [],
            None,
            [0],
            [x, x],
            [{**x, "condition": " "}],
            [x, {"condition": "Y", "predictions": {"A": "不变", "C": "升高"}}],
            [{**x, "predictions": {"A": "不变", "B": "差不多"}}],
            [{**x, "predictions": {"A": "不变"}}],
        ]:
            with self.subTest(data=bad), self.assertRaises(SystemExit):
                run(bad)


if __name__ == "__main__":
    unittest.main()
