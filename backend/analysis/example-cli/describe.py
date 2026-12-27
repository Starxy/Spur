"""Standalone example for the fixed JSON CLI transport."""

import json
import statistics
import sys

if sys.argv[1:] != ["--json"]:
    sys.exit(2)
values = json.load(sys.stdin)["values"]
print(json.dumps({"count": len(values), "min": min(values), "max": max(values),
                  "mean": statistics.fmean(values)}, allow_nan=False))
