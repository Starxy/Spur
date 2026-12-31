import hashlib
import json
from decimal import Decimal

import pytest

from spur.starters import package

from .test_method_scripts import execute, prepare


def run(paths, config):
    data = json.dumps(config).encode()
    skill = prepare(paths, "analysis", {"quantity.json": data})
    result = execute(paths, skill / "scripts/check.py")
    out = paths.root / "outputs/quantity-result.json"
    if result.returncode:
        assert not out.exists()
        return result.stderr
    info = json.loads(result.stdout)
    assert info == json.loads(out.read_bytes())
    assert info["source_sha256"] == hashlib.sha256(data).hexdigest()
    return info


def test_convert_at_exact_bound_without_intermediate_rounding(paths):
    config = json.loads(package("analysis").files["assets/quantity.json"])
    config["bounds"] = ["2.5", "2.5"]
    info = run(paths, config)
    assert info["within_bounds"] and Decimal(info["value"]) == Decimal("2.5")


def test_compare_terms_across_derived_units(paths):
    config = {
        "terms": [
            [{"value": "2", "unit": "kg"}, {"value": "45", "unit": "cm/s^2"}],
            [{"value": "-1", "unit": "N"}],
        ],
        "unit": "N",
        "bounds": [0, 4],
    }
    info = run(paths, config)
    assert not info["within_bounds"] and info["terms"] == ["0.9", "-1"]
    assert info["value"] == "-0.1"


def test_square_cubic_and_submultiples(paths):
    config = {
        "terms": [[{"value": 3, "unit": "cm", "power": 3}], [{"value": "1", "unit": "mL"}]],
        "unit": "L",
    }
    assert run(paths, config)["value"] == "0.028"


@pytest.mark.parametrize(
    "bad",
    [
        {"unit": "m*s"},
        {"value": "NaN"},
        {"value": "1e999"},
        {"value": True},
        {"unit": "x.y"},
        {"unit": "m//s"},
        {"value": 0, "power": -1},
        {"power": 0.5},
        {"power": True},
        {"power": 8},
    ],
)
def test_reject_bad_units_and_arithmetic(paths, bad):
    factor = {"unit": "m/s", "value": "1", **bad}
    assert "检查 quantity.json" in run(paths, {"terms": [[factor]], "unit": "m/s"})
