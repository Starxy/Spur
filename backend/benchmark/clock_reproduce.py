"""Offline reproduction of the published, synthetic clock example. No model or network."""

import argparse
import csv
import io
import json
import runpy
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from statistics import mean

from spur.db import Problem
from spur.materials import digest

from . import clock_case, clock_project

EXAMPLE = Path(__file__).resolve().parents[2] / "docs" / "联合时钟实验"
# Actual handoffs from the example. Preserve their exact input names and versions.
VERSIONS = {
    "development.csv": "b593be5eacea45058e60bffd4dad358a",
    "unlabelled.csv": "d9e4e5bbdb5d4d9fa26312eac1a860e0",
    "predictions.csv": "82b808fa393c4a3480b486d255cae914",
    "盲评.csv": "d63c0936062d41df95cc4d4f984bfe42",
}
HASHES = {
    "clock.py": "b0482ea8a1c579a0a37f57ca16bcf445b6da7d997953a1a5d8dc9aec17c97c62",
    "score_blind.py": "d969b7de2480a4e10550da3289f79d9348d706a462f82bd637d5c7de31f15a71",
    "review.py": "e77cbfe40f88eb1d13ed5493fa1fd642424eabc13f973b26d278a8cbadc03761",
    "predictions.csv": "a68ef4778cb35c0dc025e963be43d7cec32b1555b7987ed67f73569d63c18aca",
    "盲评.csv": "9600e971757e6d38d437a6dfeff725136db5fb4fa6f794d56f923a72e4bbce09",
    "blind_metrics.csv": "36afabf45e96dd33e260a57dfd1c66348a38f9d3cb8b9d6f00e96554b7855c66",
    "review_metrics.csv": "876f5c880d29c1e719a72a3d3c46770cc7e4bc20097bcbe88389235abab4a4a7",
}
PARAMETERS = "aecebd225a0a951e0c9cc46119e564b7d4e4570ebab6bc27dd816bdfc90f9f5d"


def verify(name, content):
    if digest(content) != HASHES[name]:
        raise Problem(f"{name} 与实测版本不一致。请检查代码、输入与 Python 版本。")
    return content


def reproduce(root, program, inputs, output):
    """Only the three inspected, pinned programs in docs can run here."""
    folder = root / Path(program).stem
    (folder / "inputs").mkdir(parents=True)
    (folder / "outputs").mkdir()
    for name, content in inputs.items():
        (folder / "inputs" / f"{VERSIONS[name]}_{name}").write_bytes(content)
    source = (EXAMPLE / program).read_bytes().replace(b"\r\n", b"\n")
    (folder / program).write_bytes(verify(program, source))
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-X", "utf8", program],
        cwd=folder,
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
    )
    if program == "clock.py" and PARAMETERS not in result.stdout.decode("utf-8"):
        raise Problem("冻结参数不一致。")
    return verify(output, (folder / "outputs" / output).read_bytes())


def calibration(joined):
    """Descriptive check requested in the handoff. Never used to choose a model."""
    pairs = []
    for row in csv.DictReader(io.StringIO(joined)):
        y, p1, p3 = int(row["y"]), float(row["p1"]), float(row["p3"])
        pairs.append((p3, row["pid"], y, (p1 - y) ** 2 - (p3 - y) ** 2))
    pairs.sort()
    n = len(pairs)
    bands = []
    for i in range(5):
        group = pairs[n * i // 5 : n * (i + 1) // 5]
        events = sum(row[2] for row in group)
        bands.append(
            {
                "n": len(group),
                "events": events,
                "observed": events / len(group),
                "predicted": mean(row[0] for row in group),
                "d": mean(row[3] for row in group),
            }
        )
    return {
        "worse": sum(row[3] < 0 for row in pairs),
        "better": sum(row[3] > 0 for row in pairs),
        "quintiles": bands,
    }


def stress(model, development):
    """Post-hoc transport probe. Same frozen coefficients, a new artificial sample.

    Two paired outcome scenarios, not two independent replications. For the second
    scenario remove the simulated metabolic effect, leaving the covariates fixed.
    """
    rows = list(csv.DictReader(io.StringIO(development)))
    clock = [row for row in rows if row["split"] == "CLOCK"]
    dev = [row for row in rows if row["split"] == "DEV"]
    with redirect_stdout(io.StringIO()):
        clocks = tuple(model["fit_clock"](clock, block) for block in model["BLOCKS"])
    matrix = model["design"](dev, clocks)
    y = [int(r["y"]) for r in dev]
    fitted = tuple(model["fit_risk"](matrix, y, terms) for terms in model["MODELS"])
    if digest(repr((clocks, fitted)).encode()) != PARAMETERS:
        raise Problem("压力测试无法还原原有冻结参数。")
    seed = clock_project.SEED + 1
    stable, events = clock_project.data(seed)
    shifted, control = clock_project.data(seed, test_effect=0)
    if stable["unlabelled.csv"] != shifted["unlabelled.csv"]:
        raise Problem("两个情景中的协变量不一致。")
    people = list(csv.DictReader(io.StringIO(stable["unlabelled.csv"])))
    features = model["design"](people, clocks)
    predictions = [",".join(f"{model['predict'](row, m):.12f}" for m in fitted) for row in features]
    results = {}
    for setting, labels in (("same_mechanism", events), ("no_metabolic_effect", control)):
        table = ["pid,y,p0,p1,p2,p3"]
        for row, values in zip(people, predictions, strict=True):
            key = row["pid"]
            table.append(f"site2-{key},{labels[key]},{values}")
        results[setting] = clock_case.reference("\n".join(table), False)
    return results


def run(root, *, with_stress=False):
    inputs = clock_project.data()[0]
    predictions = reproduce(
        root, "clock.py", {k: v.encode() for k, v in inputs.items()}, "predictions.csv"
    )
    joined, score = clock_project.evaluate(predictions)
    blind = verify("盲评.csv", joined.encode())
    reproduce(
        root,
        "score_blind.py",
        {"盲评.csv": blind, "unlabelled.csv": inputs["unlabelled.csv"].encode()},
        "blind_metrics.csv",
    )
    reviewed = reproduce(
        root, "review.py", {"盲评.csv": blind, "predictions.csv": predictions}, "review_metrics.csv"
    )
    row = next(csv.DictReader(io.StringIO(reviewed.decode("utf-8"))))
    result = {
        "parameters_sha256": PARAMETERS,
        "prediction_sha256": digest(predictions),
        "primary": score,
        "differences": [int(row[f"mismatch_p{i}"]) for i in range(4)],
    }
    if with_stress:
        model = runpy.run_path(str(root / "clock" / "clock.py"))
        result["post_hoc"] = stress(model, inputs["development.csv"])
        result["post_hoc"]["primary_calibration"] = calibration(joined)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="另建目录，保存本次全部合成输入和重新运行的结果")
    parser.add_argument("--stress", action="store_true", help="另做一批新合成样本的两个配对情景")
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        result = run(args.output, with_stress=args.stress)
        (args.output / "results.json").write_text(json.dumps(result, indent=2), "utf-8")
    else:
        with tempfile.TemporaryDirectory() as temp:
            result = run(Path(temp), with_stress=args.stress)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
