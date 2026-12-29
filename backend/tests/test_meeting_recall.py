import pytest

from benchmark.meeting_recall import evaluate, examples, summarize


def test_only_current_scoped_notes_enter_the_retrieval_exercise(tmp_path):
    pairs = examples()
    db = tmp_path / "exercise.sqlite3"
    assert len({p["question"] for p in pairs}) == len({p["unknown"] for p in pairs}) == 24
    assert evaluate(db, pairs) == {
        "pairs": 24,
        "by_keyword": 24,
        "by_sentence": 0,
        "excluded_text_hits": 0,
    }
    with pytest.raises(ValueError, match="新测试库"):
        evaluate(db, pairs)


def test_confident_neighbor_can_be_a_wrong_answer():
    report = summarize(
        [
            {"rank": 1, "answerable_top": 0.6, "unknown_top": 0.7},
            {"rank": 2, "answerable_top": 0.8, "unknown_top": 0.4},
            {"rank": 4, "answerable_top": 0.3, "unknown_top": 0.3},
        ]
    )
    assert report["top1"] == 1 and report["top3"] == 2
    assert report["unknown_scores_as_high"] == 2
    assert report["thresholds"]["0.5"] == {"correct": 1, "wrong": 1, "false_positives": 1}
    assert report["thresholds"]["0.65"] == {"correct": 0, "wrong": 1, "false_positives": 1}
