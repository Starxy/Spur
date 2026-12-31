import csv
import hashlib
import io
import math
import statistics
from pathlib import Path

BLIND = Path("inputs/d63c0936062d41df95cc4d4f984bfe42_盲评.csv")
TEST = Path("inputs/d9e4e5bbdb5d4d9fa26312eac1a860e0_unlabelled.csv")
OUTPUT = Path("outputs/blind_metrics.csv")
MODELS = ("p0", "p1", "p2", "p3")


def verified_csv(path, expected_sha256):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError(f"Unexpected input version: {path.name}")
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))


def unique_pid(row, seen):
    pid = row["pid"]
    if not pid or pid != pid.strip() or pid in seen:
        raise ValueError("Empty, malformed or duplicate pid")
    seen.add(pid)


def main():
    blind = verified_csv(
        BLIND, "9600e971757e6d38d437a6dfeff725136db5fb4fa6f794d56f923a72e4bbce09"
    )
    if blind.fieldnames != ["pid", "y", *MODELS]:
        raise ValueError("Unexpected blind scoring header")

    seen = set()
    events = 0
    errors = {model: [] for model in MODELS}
    paired = []
    p3 = []
    for row in blind:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed blind scoring row")
        unique_pid(row, seen)
        if row["y"] not in ("0", "1"):
            raise ValueError("Nonbinary label")
        y = int(row["y"])
        events += y
        probabilities = {model: float(row[model]) for model in MODELS}
        for model, probability in probabilities.items():
            if not math.isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError(f"Invalid probability in {model}")
            errors[model].append((probability - y) ** 2)
        paired.append(errors["p1"][-1] - errors["p3"][-1])
        p3.append(probabilities["p3"])

    test = verified_csv(
        TEST, "10e827e1b07012595f55b6575ef44094f087b9000a149c7859595f20241f59e0"
    )
    test_ids = set()
    for row in test:
        if row["split"] != "TEST":
            raise ValueError("Unexpected split in unlabelled input")
        unique_pid(row, test_ids)
    if seen != test_ids:
        raise ValueError("Blind scoring and TEST pid sets differ")

    n = len(seen)
    if n < 2:
        raise ValueError("At least two rows required for sample standard deviation")
    event_rate = events / n
    d = statistics.mean(paired)
    half_width = 1.96 * statistics.stdev(paired) / math.sqrt(n)
    low, high = d - half_width, d + half_width
    mean_p3 = statistics.mean(p3)
    g = abs(mean_p3 - event_rate)
    if g > 0.05 or high < 0.005:
        decision = "stop"
    elif low > 0.005:
        decision = "advance"
    else:
        decision = "hold"

    metrics = {
        "n": n,
        "events": events,
        "event_rate": event_rate,
        **{f"brier_{model}": statistics.mean(errors[model]) for model in MODELS},
        "d": d,
        "ci_low": low,
        "ci_high": high,
        "mean_p3": mean_p3,
        "g": g,
    }
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics), lineterminator="\n")
        writer.writeheader()
        writer.writerow(metrics)
    print("Both input hashes verified. Blind pids are unique and match TEST exactly.")
    print(f"All labels are binary and all four probability columns are finite in [0, 1]. n={n}, events={events}.")
    print(f"Decision={decision}, d={d:.12f}, CI=[{low:.12f}, {high:.12f}], g={g:.12f}.")


if __name__ == "__main__":
    main()
