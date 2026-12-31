"""Check a sum of products using SI dimensions. Input is data, never evaluated code."""

import hashlib
import json
import re
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

# Exponents of length, mass, time, current, temperature, amount.
UNITS = {
    "1": (1, (0, 0, 0, 0, 0, 0)),
    "m": (1, (1, 0, 0, 0, 0, 0)),
    "kg": (1, (0, 1, 0, 0, 0, 0)),
    "s": (1, (0, 0, 1, 0, 0, 0)),
    "A": (1, (0, 0, 0, 1, 0, 0)),
    "K": (1, (0, 0, 0, 0, 1, 0)),
    "mol": (1, (0, 0, 0, 0, 0, 1)),
    "Hz": (1, (0, 0, -1, 0, 0, 0)),
    "N": (1, (1, 1, -2, 0, 0, 0)),
    "J": (1, (2, 1, -2, 0, 0, 0)),
    "W": (1, (2, 1, -3, 0, 0, 0)),
    "Pa": (1, (-1, 1, -2, 0, 0, 0)),
    "C": (1, (0, 0, 1, 1, 0, 0)),
    "V": (1, (2, 1, -3, -1, 0, 0)),
    "T": (1, (0, 1, -2, -1, 0, 0)),
    "L": ("1e-3", (3, 0, 0, 0, 0, 0)),
}
for symbol, factor, base in (
    ("km", 1000, "m"),
    ("cm", "1e-2", "m"),
    ("mm", "1e-3", "m"),
    ("um", "1e-6", "m"),
    ("nm", "1e-9", "m"),
    ("g", "1e-3", "kg"),
    ("mg", "1e-6", "kg"),
    ("min", 60, "s"),
    ("h", 3600, "s"),
    ("ms", "1e-3", "s"),
    ("us", "1e-6", "s"),
    ("kPa", 1000, "Pa"),
    ("kJ", 1000, "J"),
    ("kW", 1000, "W"),
    ("mL", "1e-6", "L"),
):
    UNITS[symbol] = (factor, UNITS[base][1])


def number(value):
    text = str(value)
    if len(text) > 64 or not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?", text
    ):
        raise ValueError("请输入有限十进制数。")
    value = Decimal(text)
    if abs(value.adjusted()) > 100:
        raise ValueError("数值超出本脚本的复核范围。")
    return Fraction(value)


def multiply(left, right, power):
    scale, dims = right
    return left[0] * Fraction(scale) ** power, tuple(
        a + power * b for a, b in zip(left[1], dims, strict=True)
    )


def unit(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 64:
        raise ValueError("请检查单位写法。")
    result = (Fraction(1), UNITS["1"][1])
    pieces = re.split(r"([*/])", text)
    for i in range(0, len(pieces), 2):
        match = re.fullmatch(r"(1|[a-zA-Z]+)(?:\^(-?[0-6]))?", pieces[i])
        if not match or match[1] not in UNITS:
            raise ValueError(f"未识别单位 {pieces[i]}。")
        power = int(match[2] or 1)
        result = multiply(result, UNITS[match[1]], -power if i and pieces[i - 1] == "/" else power)
    return result


def decimal_text(x):
    return str(Decimal(x.numerator) / Decimal(x.denominator))


def check(data):
    if set(data) - {"unit", "terms", "bounds"}:
        raise ValueError("存在未知字段。")
    scale, dims = unit(data["unit"])
    terms = data["terms"]
    if not isinstance(terms, list) or not 1 <= len(terms) <= 128:
        raise ValueError("需要 1 至 128 项。")
    values = []
    for n, term in enumerate(terms, 1):
        if not isinstance(term, list) or not 1 <= len(term) <= 32:
            raise ValueError("每项需要 1 至 32 个因子。")
        current = unit("1")
        for factor in term:
            power = factor.get("power", 1)
            if (
                set(factor) - {"value", "unit", "power"}
                or type(power) is not int
                or not -6 <= power <= 6
            ):
                raise ValueError(f"第 {n} 项因子或幂次不合法。")
            k, d = unit(factor["unit"])
            current = multiply(current, (number(factor["value"]) * k, d), power)
        if current[1] != dims:
            raise ValueError(f"第 {n} 项与目标单位量纲不同。")
        values.append(current[0] / scale)
    value = sum(values)
    result = {
        "terms": [decimal_text(v) for v in values],
        "value": decimal_text(value),
        "unit": data["unit"],
    }
    if "bounds" in data:
        bounds = data["bounds"]
        if not isinstance(bounds, list) or len(bounds) != 2 or number(bounds[0]) > number(bounds[1]):
            raise ValueError("上下界无效。")
        result["within_bounds"] = number(bounds[0]) <= value <= number(bounds[1])
    return result


if __name__ == "__main__":
    try:
        out = Path("outputs")
        out.mkdir(exist_ok=True)
        file = out / "quantity.json"
        if not file.exists():
            (file,) = [
                p
                for p in Path("inputs").iterdir()
                if re.sub("^[0-9a-f]{32}_", "", p.name) == "quantity.json"
            ]
        raw = file.read_bytes()
        with localcontext() as ctx:
            ctx.prec = 50
            result = check(json.loads(raw.decode("utf-8-sig"), parse_float=Decimal))
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        text = json.dumps(result, ensure_ascii=False)
        (out / "quantity-result.json").write_text(text, encoding="utf-8")
        print(text)
    except (
        OSError,
        ArithmeticError,
        AttributeError,
        TypeError,
        KeyError,
        ValueError,
        RecursionError,
    ) as exc:
        raise SystemExit(f"请检查 quantity.json。{exc}") from None
