"""Synthetic coverage tests. Keys identify rows, not real people."""

import pytest

from spur import native, resources, rooms, service
from spur.db import new_id
from spur.models import Member, Participant, Post, Room

from .test_literature import desk
from .test_teams import invoke
from .test_work import start


def test_composite_alignment_retains_leading_zeros_and_repeated_visits(paths):
    job, ids, _ = desk(
        paths,
        {
            "a.csv": "\ufeffid,v,x\n01,A,1\n01,B,2\n1,A,NA\n2,C,4\n2,C,5\n,A,NaN\n 3 ,A,-inf\n",
            "b.tsv": "key\tvisit\n01\tA\n2\tC\n3\tA\nNA\tB\n",
        },
        ["inspect_tables"],
    )
    assert "inspect_tables" in native.prompt(job, [])
    result = invoke(
        job, "inspect_tables", ids=ids, keys=["id", "v"], right_keys=["key", "visit"], missing=["NA"]
    )
    assert result["alignment"] == {
        "common_keys": 2,
        "one_to_one_keys": 1,
        "repeated_common_keys": 1,
        "same_nonempty_key_set": False,
    }
    left, right = result["scope"]
    assert left["id"] == ids[0] and right["id"] == ids[1] and right["rows"] == 4
    assert left["columns"][-1] == {"name": "x", "missing": 1, "numeric": 4}
    assert left["key_summary"] == {
        "keys": ["id", "v"],
        "missing_rows": 1,
        "padded_rows": 1,
        "distinct": 5,
        "repeated_keys": 1,
        "extra_rows": 1,
        "outside_intersection": 3,
    }
    assert right["key_summary"]["outside_intersection"] == 1
    assert "alignment" not in invoke(job, "inspect_tables", ids=ids)


def test_intersection_is_across_all_sources_and_not_just_pairs(paths):
    job, ids, _ = desk(
        paths,
        {"a.csv": "id\n1\n2\n3", "b.csv": "id\n2\n3\n4", "c.csv": "id\n3\n4\n1"},
        ["inspect_tables"],
        "agy",
    )
    result = invoke(job, "inspect_tables", ids=ids, keys=["id"])
    assert result["alignment"]["common_keys"] == 1
    assert all(s["key_summary"]["outside_intersection"] == 2 for s in result["scope"])
    assert "error" in invoke(job, "inspect_tables", ids=ids, keys=["id"], right_keys=["id"])


def test_empty_tables_and_repeated_identifiers_do_not_manufacture_pairs(paths):
    job, ids, _ = desk(
        paths,
        {"a.csv": "id\n", "b.csv": "id\nNA", "c.csv": "id\n01\n01", "d.csv": "id\n01"},
        ["inspect_tables"],
    )
    empty = invoke(job, "inspect_tables", ids=ids[:2], keys=["id"], missing=["NA"])
    assert empty["alignment"]["common_keys"] == 0 and not empty["alignment"]["same_nonempty_key_set"]
    repeated = invoke(job, "inspect_tables", ids=ids[2:], keys=["id"])
    assert repeated["alignment"]["common_keys"] == 1 and repeated["alignment"]["same_nonempty_key_set"]
    assert repeated["alignment"]["one_to_one_keys"] == 0


def test_shared_keys_do_not_imply_complete_or_numeric_measurements(paths):
    job, ids, _ = desk(
        paths,
        {
            "a.csv": 'id,v,x\n01,A,1\n02,A,2\n03,A,"X\nY"\n04,A,4\n05,A,6\n06,A,7\n06,A,8',
            "b.tsv": "id\tv\ty\n01\tA\t2\n02\tA\tNA\n03\tA\t3\n04\tB\t4\n05\tA\t-Inf\n06\tA\t7",
            "c.csv": "id,v,z\n01,A,3\n02,A,oops\n03,A,5\n04,A,8\n05,A,2\n06,A,NA",
        },
        ["inspect_tables"],
    )
    result = invoke(
        job, "inspect_tables", ids=ids, keys=["id", "v"], measurements=["x", "y", "z"], missing=["NA"]
    )
    assert result["alignment"]["common_keys"] == 5
    assert result["alignment"]["one_to_one_keys"] == 4
    values = result["measurements"]
    assert values["columns"] == ["x", "y", "z"]
    assert values["nonmissing_keys"] == 3 and values["finite_keys"] == 1
    assert values["missing_keys"] == 1 and values["nonnumeric_keys"] == 2
    # One set can have both a missing value and a nonnumeric one. Count it once.
    for number, issue, expected in [
        (1, "missing", [(2, 3, "02\tA\tNA")]),
        (0, "nonnumeric", [(3, 4, '03,A,"X\nY"')]),
        (0, "unmatched", [(4, 6, "04,A,4")]),
        (0, "repeated", [(6, 8, "06,A,7"), (7, 9, "06,A,8")]),
    ]:
        samples = result["scope"][number]["examples"][issue]
        for sample, (row, line, text) in zip(samples, expected, strict=True):
            assert (sample["row"], sample["line"]) == (row, line)
            raw = invoke(
                job, "read_material", id=ids[number], offset=sample["offset"], length=sample["length"]
            )
            assert raw["text"] == text
    assert "missing" not in result["scope"][2]["examples"]
    assert "measurements" not in invoke(job, "inspect_tables", ids=ids, keys=["id"])


def test_long_unicode_source_returns_only_the_exact_multiline_record(paths):
    text = "编号,值\r\n" + "".join(f"{i:06d},{i % 4}\r\n" for i in range(49999))
    row = '049999,"无效🕰️\r\n原件"'
    files = {
        "a.csv": "\ufeff" + text + row + "\r\n",
        "b.csv": text + "049999,7\r\n",
        "c.csv": text + "049999,3\r\n",
    }
    job, ids, _ = desk(paths, files, ("inspect_tables",))
    result = invoke(job, "inspect_tables", ids=ids, keys=["编号"], measurements=["值"])
    assert result["measurements"]["finite_keys"] == 49999
    point = result["scope"][0]["examples"]["nonnumeric"][0]
    assert point == {"row": 50000, "line": 50001, "offset": len(text), "length": len(row)}
    raw = invoke(job, "read_material", id=ids[0], offset=point["offset"], length=point["length"])
    assert raw["text"] == row
    job.finish("done")


def test_value_column_is_explicit_and_independent_of_profile_paging(paths):
    job, ids, _ = desk(
        paths, {"a.csv": "id,x\n001,0\n002,\n", "b.csv": "id,x\n001,-2.5\n002,4"}, ["inspect_tables"]
    )
    data = invoke(job, "inspect_tables", ids=ids, keys=["id"], measurements=["x"], column_offset=16)
    assert data["scope"][0]["columns"] == []
    assert data["measurements"]["columns"] == ["x", "x"]
    assert data["measurements"]["finite_keys"] == 1 and data["measurements"]["missing_keys"] == 1
    for args in [
        {"ids": ids, "measurements": ["x"]},
        {"ids": ids[:1], "keys": ["id"], "measurements": ["x"]},
        {"ids": ids, "keys": ["id"], "measurements": ["x", "z"]},
        {"ids": ids, "keys": ["id"], "measurements": ["id"]},
        {"ids": ids, "keys": ["id"], "measurements": ["x"] * 3},
    ]:
        assert "error" in invoke(job, "inspect_tables", **args)


def test_paginated_profiles_include_all_data_and_csv_record_offsets(paths):
    header = ",".join(f"c{i}" for i in range(20))
    row = ",".join(map(str, range(19))) + ', "value"\n'
    multiline = ",".join(map(str, range(19))) + ',"text\nline"'
    job, ids, _ = desk(paths, {"table.csv": header + "\n" + row + multiline}, ["inspect_tables"])
    first = invoke(job, "inspect_tables", ids=ids, keys=["c19"])["scope"][0]
    assert first["rows"] == 2 and len(first["columns"]) == first["next_column_offset"] == 16
    last = invoke(job, "inspect_tables", ids=ids, column_offset=16, keys=["c19"])["scope"][0]
    assert len(last["columns"]) == 4 and last["next_column_offset"] is None
    assert last["key_summary"] == first["key_summary"] and last["columns"][-1]["numeric"] == 0


@pytest.mark.parametrize(
    "name,text",
    [
        ("a.csv", "x,x\n1,2"),
        ("a.tsv", "id\tx\n1"),
        ("a.csv", 'id,x\n2,"unfinished'),
        ("a.md", "id\n1"),
        ("a.csv", " ,id\n1,2"),
        ("a.csv", "id\n" + "1\n" * 100001),
    ],
)
def test_ambiguous_scope_cannot_return_partial_counts(paths, name, text):
    job, ids, _ = desk(paths, {"good.csv": "id\n1", name: text}, ["inspect_tables"])
    result = invoke(job, "inspect_tables", ids=ids)
    assert list(result) == ["error"]


def test_tool_is_narrowed_per_recipient_and_per_table(paths):
    job, ids, _ = desk(paths, {"a.csv": "id\n1", "b.csv": "id\n1"}, ["inspect_tables"])
    assert "error" in invoke(job, "inspect_tables", ids=[ids[0], new_id()])
    for args in (
        {"ids": []},
        {"ids": ids + ids},
        {"ids": ids, "keys": ["id", "id"]},
        {"ids": ids, "keys": ["no_column"]},
    ):
        assert "error" in invoke(job, "inspect_tables", **args)
    job.finish("done")
    lead = service.save_member(
        paths.database, Member(name="主持", role="协调", runtime="codex", model="model")
    )
    people = [lead, job.member]
    entry = rooms.save(
        paths.database,
        Room(
            kind="project",
            title="表格",
            goal="核对",
            lead_id=lead["id"],
            members=[
                Participant(member_id=p["id"], revision=1, materials=ids[:1], **resources.policy(p))
                for p in people
            ],
        ),
    )
    rooms.send(
        paths.database,
        entry["id"],
        Post(
            native_tools=False,
            id=new_id(),
            revision=1,
            kind="assign_task",
            body="核对",
            recipients=[job.member["id"]],
        ),
    )
    work = start(paths, job.member["id"])
    assert invoke(work, "inspect_tables", ids=ids[:1])["scope"][0]["rows"] == 1
    assert "error" in invoke(work, "inspect_tables", ids=ids)
    assert "error" in invoke(work, "search_literature", terms=["id"])
