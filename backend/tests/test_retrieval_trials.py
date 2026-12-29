"""Data and permission checks for the optional offline benchmarks. No model downloads."""

import pytest

from benchmark.hybrid_recall import compare, fuse, lexical, rerank_cases
from benchmark.workbench_scale import COMMON, Size, local_search, populate, run
from spur import memory
from spur.db import new_id, transaction


def test_project_scale_checks_history_and_never_reuses_a_workbench(tmp_path):
    path = tmp_path / "scale.sqlite3"
    score = run(path, Size(3, 3, 85, 7, 50), 2)
    stats = score["measurements"]
    assert score["edit_versions"] == 3
    assert stats["project"]["json_bytes"] > stats["page40"]["json_bytes"]
    for term in ("common", "rare"):
        assert (
            len({stats[prefix + term]["json_bytes"] for prefix in ("", "scope_first_", "split_")}) == 1
        )
    before = path.read_bytes()
    with pytest.raises(ValueError, match="临时数据库"):
        populate(path, Size(2, 2, 80, 1, 50))
    assert path.read_bytes() == before


def test_two_sorted_streams_preserve_current_version_and_global_order(tmp_path):
    path = tmp_path / "streams.sqlite3"
    key, _, question, _ = populate(path, Size(2, 2, 80, 1, 50))
    scope = {"room_id": key, "room_revision": 1}
    with transaction(path) as db:
        for i in range(100):
            where = scope if i % 2 else {}
            note = memory.Note(id=new_id(), version=0, body=f"{COMMON}批次{i}", **where)
            memory.save(db, note)
            if i % 4 == 0:
                memory.save(db, note.model_copy(update={"version": 1, "retired": True}))
        # Exercise the rowid tie-breaker independently of wall clock granularity.
        db.execute("UPDATE memories SET created_at='2026-12-29T00:00:00.000+00:00'")
    form = memory.Search(view="available", room_id=key, question_id=question, query=COMMON)
    reference = memory.search(path, form)
    assert {m["scope"] for m in reference["items"]} == {"team", "project"}
    assert local_search(path, form, split=True) == local_search(path, form) == reference
    with pytest.raises(ValueError, match="首批"):
        local_search(path, form.model_copy(update={"offset": 40}), split=True)


def test_lexical_and_fusion_use_only_authorized_passages(tmp_path):
    report = compare(tmp_path / "rank.sqlite3")
    assert len(report["cues"]) == 24
    assert 0 < report["lexical"]["top1"] <= report["lexical"]["top3"] < 24
    assert lexical(["联系 Du 核对 P3。", "原文图 2"], ["du", "Ｐ３", "？"]) == [[0], [0], []]
    assert fuse([0, 1, 2], [1, 0, 3], limit=2) == [0, 1]


def test_reranker_preserves_passage_ids_and_unanswerable_comparison():
    docs = ["not retrieved", "target", "second"]

    def score(query, passages):
        assert passages == ["second", "target"]
        return [0.4, 0.7] if query == "known" else [1.0, -0.1]

    result = rerank_cases([(docs, "known"), (docs, "missing")], [[2, 1], [2, 1]], [1], score)
    assert result["top1"] == result["top3"] == result["unknown_as_high"] == 1
    assert result["answerable_scores"] == [0.7] and result["unknown_scores"] == [1.0]
