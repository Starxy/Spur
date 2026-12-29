"""Check the synthetic answer key separately from the members' inputs."""

import csv
import io
import math
from collections import defaultdict

from benchmark import research_case

from .test_literature import desk
from .test_teams import invoke


def test_three_clocks_and_two_corrections():
    sources = research_case.sources()
    counts = defaultdict(lambda: defaultdict(list))
    for name, text in sources.items():
        if name.endswith(".csv"):
            for row in csv.DictReader(io.StringIO(text)):
                counts[row["station_id"], row["visit"]][name].append(row["offset_ms"])
    common = [record for record in counts.values() if len(record) == 3]
    unique = [x for x in common if all(len(values) == 1 for values in x.values())]
    assert (len(common), len(unique)) == (117, 116)

    def usable(record):
        try:
            return all(math.isfinite(float(v[0])) for v in record.values())
        except ValueError:
            return False

    assert sum(map(usable, unique)) == 113
    for edit in csv.DictReader(io.StringIO(research_case.PATCH)):
        record = counts[edit["station_id"], edit["visit"]]
        assert record[edit["原件"]] == [edit["原值"]]
        record[edit["原件"]] = [edit["更正值"]]
    assert sum(map(usable, unique)) == 115


def test_synthetic_exports_and_table_totals_via_runtime_tools(paths):
    job, ids, _ = desk(paths, research_case.sources(), ("inspect_tables", "search_literature"))
    studies = invoke(job, "search_literature", ids=ids[1:3], terms=["station clocks"])
    assert (studies["total_hits"], studies["distinct_dois"]) == (3, 2)
    table = invoke(
        job,
        "inspect_tables",
        ids=ids[3:],
        keys=["station_id", "visit"],
        missing=["NA"],
        measurements=["offset_ms"],
    )
    assert table["alignment"]["common_keys"] == 117
    assert table["alignment"]["one_to_one_keys"] == 116
    assert table["measurements"]["finite_keys"] == 113
    assert table["measurements"]["missing_keys"] == 2
    assert table["measurements"]["nonnumeric_keys"] == 1
    job.finish("done")
