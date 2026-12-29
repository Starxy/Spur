import json
from dataclasses import asdict

import pytest

from benchmark.check_answers import grade, rule
from benchmark.public_tasks import BBH, PHYSICS, SOURCES, WRITING, permutation, tasks


def test_frozen_splits_disjoint_and_prompt_has_no_grading_fields(monkeypatch):
    assert not set(WRITING["base"]).intersection(WRITING["reserve"])
    for subject in PHYSICS["base"]:
        assert not set(PHYSICS["base"][subject]).intersection(PHYSICS["reserve"][subject])
    for name in BBH:
        assert sorted(permutation(name, 250)) == list(range(250))

    def fake(src, _):
        return [
            {
                "key": i,
                "prompt": f"write {i}",
                "input": f"order {i}",
                "target": "PRIVATE",
                "instruction_id_list": ["PRIVATE-TEST"],
                "kwargs": [{"x": "PRIVATE"}],
                "problem_text": f"physics {i}",
                "answer_number": "PRIVATE",
                "solution": "PRIVATE-SOLUTION",
                "unit": "m",
            }
            for i in {*WRITING["base"], *WRITING["reserve"], *range(250)}
        ]

    monkeypatch.setattr(type(SOURCES["fund"]), "read", fake)
    seen = set()
    for split, size in (("base", 36), ("reserve", 30)):
        prompts, keys = tasks(None, split)
        assert len(prompts) == len(keys) == size
        assert not set(prompts).intersection(seen)
        seen.update(prompts)
        for i, prompt in prompts.items():
            assert "PRIVATE" not in json.dumps(asdict(prompt))
            assert "PRIVATE" in json.dumps(keys[i])
            assert len(prompt.fingerprint) == 64


def test_strict_instruction_checks_and_boundaries():
    key = {
        "kind": "rules",
        "rules": [
            ("keywords:existence", {"keywords": ["lot"]}),
            ("keywords:forbidden_words", {"forbidden_words": ["cat"]}),
            ("keywords:frequency", {"keyword": "lot", "relation": "less than", "frequency": 2}),
            ("keywords:frequency", {"keyword": "lot", "relation": "at least", "frequency": 1}),
            ("punctuation:no_comma", {}),
            ("length_constraints:number_words", {"num_words": 2, "relation": "at least"}),
        ],
    }
    assert grade(key, "LOT catalog")["pass"]
    assert not grade(key, "")["pass"]
    assert not grade(key, "lot")["pass"]
    assert not grade(key, "lot cat")["pass"]
    assert not grade(key, "lot lot")["pass"]
    assert not grade(key, "lot, catalog")["pass"]
    assert not grade({"kind": "rules", "rules": [("punctuation:no_comma", {})]}, "  ")["pass"]
    with pytest.raises(ValueError, match="未知计数"):
        rule("", "length_constraints:number_words", {"num_words": 1, "relation": "unknown"})
    with pytest.raises(ValueError, match="未实现"):
        rule("", "unknown", {})


@pytest.mark.parametrize(
    "name,params,yes,no",
    [
        ("startend:quotation", {}, '  "test" ', '"test'),
        ("combination:two_responses", {}, "a ****** b", "a ****** a"),
        ("combination:two_responses", {}, "******a******b******", "a************b"),
        ("detectable_content:postscript", {"postscript_marker": "P.P.S"}, "P.P.S draft", "PS hi"),
        ("detectable_content:number_placeholders", {"num_placeholders": 2}, "[a][b]", "[a] b"),
        ("detectable_format:number_bullet_lists", {"num_bullets": 2}, "* a\n- b", "**a**\n* b"),
        ("detectable_format:json_format", {}, '```json\n{"ok":true}\n```', "{} extra"),
        (
            "keywords:letter_frequency",
            {"letter": "c", "let_frequency": 1, "let_relation": "less than"},
            "Hi",
            "Hi C",
        ),
    ],
)
def test_rules(name, params, yes, no):
    assert rule(yes, name, params)
    assert not rule(no, name, params)


def test_strict_numeric_and_choice_grading():
    key = {"kind": "number", "target": "-2"}
    for wrong in ("-1.89", "-2.101", "2", "error -2", "-2 m", "nan", "+inf", "-2\n3", "1e999999"):
        assert not grade(key, wrong)["pass"]
    for right in ("-1.90", "-2.10", " -2. ", "-20e-1"):
        assert grade(key, right)["pass"]
    assert grade({"kind": "number", "target": 0}, "0.0")["pass"]
    assert grade({"kind": "option", "target": "(C)"}, "(C)\n")["pass"]
    assert not grade({"kind": "option", "target": "(C)"}, "A or (C)")["pass"]
    assert not grade({"kind": "integer", "target": "5"}, "5.0")["pass"]
