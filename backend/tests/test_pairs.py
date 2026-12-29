import pytest

from benchmark.pairs import paired


def sample(*passed, mode="spur"):
    return {
        "mode": mode,
        "engine": "agy",
        "models": {"agy": "test"},
        "effort": "high",
        "rows": [
            {
                "id": str(i),
                "group": "office",
                "question_sha256": str(i),
                "pass": ok,
                "tokens": i + 1,
                "seconds": 10 + i,
                "answer": "hidden",
            }
            for i, ok in enumerate(passed)
        ],
    }


def test_matching_by_id_and_exact_pairs_without_releasing_answers():
    left = sample(False, False, False, False, True, mode="native")
    right = sample(True, True, True, False, True)
    right["rows"].reverse()
    right["rows"][0]["tokens"] = None
    right["rows"][0]["seconds"] = 100
    result = paired(left, right, detail=True)
    assert result["n"] == 5 and result["both_passed"] == 1 and result["both_missed"] == ["3"]
    assert result["only_right"] == ["0", "1", "2"] and result["only_left"] == []
    assert result["discordant_exact_p"] == 0.25
    assert result["median_paired_seconds_right_minus_left"] == 0
    assert result["left"]["tokens"] == 15 and result["right"]["tokens"] is None
    assert "hidden" not in str(result) and result["pairs"][0]["id"] == "0"


def test_descriptive_comparison_for_paper_team():
    left, right = sample(True), sample(False, mode="team")
    right["models"]["codex"] = "other"
    for arm in (left, right):
        arm["rows"][0].update(
            group="qasper", format=True, answer_pass=True, evidence_f1=1 if arm is left else 0.5
        )
    result = paired(left, right)
    assert result["right"]["evidence_f1"] == 0.5 and result["only_left"] == ["0"]
    assert result["different_team_budget"] and result["discordant_exact_p"] is None
    with pytest.raises(ValueError, match="单人组"):
        paired(right, right)


def test_no_post_hoc_subset_or_substitution():
    data = sample(True, False)
    with pytest.raises(ValueError, match="缺失"):
        paired(data, sample(False))
    with pytest.raises(ValueError, match="重复"):
        paired(data, {**data, "rows": [*data["rows"], data["rows"][0]]})
    with pytest.raises(ValueError, match="模型"):
        paired(data, {**data, "models": {"agy": "other"}})
    with pytest.raises(ValueError, match="题面"):
        paired(data, {**data, "rows": [data["rows"][0], dict(data["rows"][1], question_sha256="new")]})
    assert paired(data, data)["discordant_exact_p"] is None
