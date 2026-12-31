import csv
import hashlib
import io
import math
import random
import statistics as stats
import sys
from pathlib import Path

DEV_SHA = "9f5098b3b89b3db97708f79b4b3e01efb9d89986ccdcc97840a8d9f11ffb911d"
TEST_SHA = "10e827e1b07012595f55b6575ef44094f087b9000a149c7859595f20241f59e0"
BLOCKS = [tuple(f"{prefix}{i}" for i in range(1, 5)) for prefix in "PM"]
MODELS = [(0, 1), (0, 1, 2), (0, 1, 3), (0, 1, 2, 3)]
RIDGE = 1.0  # Penalty on standardized slopes only, summed log loss.


def read(suffix, digest, fields):
    path, = Path("inputs").glob(f"*_{suffix}.csv")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected input version: {suffix}")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if set(reader.fieldnames or ()) != set(fields):
        raise ValueError(f"Unexpected columns: {suffix}")
    rows = list(reader)
    if not rows or len({row["pid"] for row in rows}) != len(rows):
        raise ValueError(f"Empty input or duplicate identifiers: {suffix}")
    return rows


def dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def solve(matrix, rhs):
    """Solve a small dense linear system by elimination with pivoting."""
    a = [list(row) + [value] for row, value in zip(matrix, rhs)]
    n = len(a)
    for j in range(n):
        pivot = max(range(j, n), key=lambda i: abs(a[i][j]))
        a[j], a[pivot] = a[pivot], a[j]
        if abs(a[j][j]) < 1e-12:
            raise ValueError("Singular fit")
        for i in range(j + 1, n):
            ratio = a[i][j] / a[j][j]
            for k in range(j, n + 1):
                a[i][k] -= ratio * a[j][k]
    result = [0.0] * n
    for i in reversed(range(n)):
        result[i] = (a[i][-1] - dot(a[i][i + 1:n], result[i + 1:])) / a[i][i]
    return result


def number(row, field):
    value = float(row[field])
    if not math.isfinite(value):
        raise ValueError(f"Nonfinite value: {field}")
    return value


def fit_clock(rows, block):
    ages = [number(row, "age") for row in rows]
    x = [[1.0] + [number(row, field) for field in block] for row in rows]
    cols = list(zip(*x))
    beta = solve([[dot(u, v) for v in cols] for u in cols],
                 [dot(u, ages) for u in cols])
    fitted = [dot(beta, row) for row in x]
    slope, intercept = stats.linear_regression(ages, fitted)
    rmse = math.sqrt(stats.mean((p - a) ** 2 for p, a in zip(fitted, ages)))
    print(f"CLOCK {block[0][0]} apparent RMSE={rmse:.6f} age slope={slope:.6f}")
    return tuple(beta), slope, intercept


def design(rows, clocks):
    values = []
    for row in rows:
        age = number(row, "age")
        v = [age, number(row, "x")]
        for block, (beta, slope, intercept) in zip(BLOCKS, clocks):
            predicted_age = dot(beta, [1.0] + [number(row, f) for f in block])
            v.append(predicted_age - (intercept + slope * age))
        values.append(tuple(v))
    return values


def logistic(z):
    e = math.exp(-abs(z))
    return 1 / (1 + e) if z >= 0 else e / (1 + e)


def transform(row, indices, means, scales):
    return [1.0] + [(row[i] - m) / s for i, m, s in zip(indices, means, scales)]


def fit_risk(rows, outcomes, indices):
    means = tuple(stats.mean(row[i] for row in rows) for i in indices)
    scales = tuple(stats.pstdev(row[i] for row in rows) or 1 for i in indices)
    x = [transform(row, indices, means, scales) for row in rows]
    cols = list(zip(*x))
    beta = [0.0] * len(cols)
    penalty = [0.0] + [RIDGE] * len(indices)

    def loss(b):
        logits = [dot(row, b) for row in x]
        return math.fsum(max(z, 0) - y * z + math.log1p(math.exp(-abs(z)))
                         for z, y in zip(logits, outcomes)) + 0.5 * dot(
                             penalty, [v * v for v in b])

    for _ in range(100):
        probs = [logistic(dot(row, beta)) for row in x]
        errors = [y - p for y, p in zip(outcomes, probs)]
        weights = [p * (1 - p) for p in probs]
        hessian = [[dot([w * v for w, v in zip(weights, u)], vcol)
                    + (penalty[i] if i == j else 0.0)
                    for j, vcol in enumerate(cols)] for i, u in enumerate(cols)]
        step = solve(hessian, [dot(col, errors) - pen * b
                               for col, pen, b in zip(cols, penalty, beta)])
        if max(map(abs, step)) < 1e-9:
            return indices, means, scales, tuple(beta)
        current = loss(beta)
        rate = 1.0
        while rate >= 2 ** -20:
            candidate = [b + rate * delta for b, delta in zip(beta, step)]
            if loss(candidate) <= current + 1e-12:
                beta = candidate
                break
            rate *= 0.5
        else:
            raise RuntimeError("Logistic line search failed")
    raise RuntimeError("Logistic fit did not converge")


def predict(row, model):
    indices, means, scales, beta = model
    return logistic(dot(transform(row, indices, means, scales), beta))


def check_dev(rows, y):
    rng = random.Random(20261231)
    folds = [[] for _ in range(5)]
    for outcome in (0, 1):
        indices = [i for i, value in enumerate(y) if value == outcome]
        rng.shuffle(indices)
        for j, i in enumerate(indices):
            folds[j % len(folds)].append(i)
    oof = [None] * len(rows)
    for fold in folds:
        held = set(fold)
        train = [i for i in range(len(rows)) if i not in held]
        fitted = [fit_risk([rows[i] for i in train], [y[i] for i in train], m)
                  for m in MODELS]
        for i in fold:
            oof[i] = [predict(rows[i], model) for model in fitted]
    print(f"DEV n={len(y)} events={sum(y)} event_rate={stats.mean(y):.6f}")
    errors = [[(p - outcome) ** 2 for p, outcome in zip(column, y)]
              for column in zip(*oof)]
    for j, (err, column) in enumerate(zip(errors, zip(*oof))):
        print(f"DEV OOF p{j} Brier={stats.mean(err):.6f} mean={stats.mean(column):.6f}")
    differences = [a - b for a, b in zip(errors[1], errors[3])]
    d = stats.mean(differences)
    half = 1.96 * stats.stdev(differences) / math.sqrt(len(differences))
    print(f"DEV OOF d={d:.6f} descriptive_interval=[{d-half:.6f},{d+half:.6f}]")
    order = sorted(range(len(y)), key=lambda i: oof[i][3])
    for group in range(5):
        subset = order[group * len(y) // 5:(group + 1) * len(y) // 5]
        print(f"DEV OOF p3 quintile={group+1} n={len(subset)} "
              f"mean={stats.mean(oof[i][3] for i in subset):.6f} "
              f"observed={stats.mean(y[i] for i in subset):.6f}")


def main():
    if sys.argv[1:] not in ([], ["dev-only"]):
        raise ValueError("Expected no arguments or dev-only")
    fields = ("pid", "split", "age", "x", *BLOCKS[0], *BLOCKS[1])
    development = read("development", DEV_SHA, (*fields, "y"))
    if {row["split"] for row in development} != {"CLOCK", "DEV"}:
        raise ValueError("Unexpected development partitions")
    clock = [row for row in development if row["split"] == "CLOCK"]
    dev = [row for row in development if row["split"] == "DEV"]
    print(f"CLOCK n={len(clock)}")
    clocks = tuple(fit_clock(clock, block) for block in BLOCKS)
    rows = design(dev, clocks)
    if {row["y"] for row in dev} != {"0", "1"}:
        raise ValueError("Expected binary DEV outcomes")
    y = [int(row["y"]) for row in dev]
    check_dev(rows, y)
    frozen = tuple(fit_risk(rows, y, m) for m in MODELS)
    fingerprint = hashlib.sha256(repr((clocks, frozen)).encode()).hexdigest()
    print(f"Frozen parameter SHA256={fingerprint}")
    if sys.argv[1:]:
        return

    test = read("unlabelled", TEST_SHA, fields)
    if {row["split"] for row in test} != {"TEST"}:
        raise ValueError("Unexpected inference partition")
    if {row["pid"] for row in test} & {row["pid"] for row in development}:
        raise ValueError("Overlapping identifiers")
    test_rows = design(test, clocks)
    output = Path("outputs/predictions.csv")
    header = ["pid", "p0", "p1", "p2", "p3"]
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        for sample, row in zip(test, test_rows):
            writer.writerow([sample["pid"], *(f"{predict(row, m):.12f}" for m in frozen)])
    with output.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        saved = list(reader)
    assert reader.fieldnames == header
    assert [r["pid"] for r in saved] == [r["pid"] for r in test]
    assert all(0 <= float(r[h]) <= 1 and len(r[h].split(".")[1]) == 12
               for r in saved for h in header[1:])
    print(f"Verified output rows={len(saved)} SHA256="
          f"{hashlib.sha256(output.read_bytes()).hexdigest()}")
    for name, dev_col, test_col in zip(
            ("age", "x", "P departure", "M departure"), zip(*rows), zip(*test_rows)):
        print(f"Feature {name}: DEV mean={stats.mean(dev_col):.6f} "
              f"SD={stats.pstdev(dev_col):.6f}; TEST mean={stats.mean(test_col):.6f} "
              f"SD={stats.pstdev(test_col):.6f}")


if __name__ == "__main__":
    main()
