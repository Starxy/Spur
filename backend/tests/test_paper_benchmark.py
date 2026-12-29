import json

import pytest

from benchmark import qasper, single
from spur.config import Paths


def sample(number, answer):
    body = "A" * 9100

    def label(where):
        return {
            "answer": {
                "yes_no": answer,
                "unanswerable": False,
                "extractive_spans": [],
                "free_form_answer": "",
                "evidence": where,
            }
        }

    q = {
        "question_id": f"q{number}",
        "question": "Is it stated?",
        "answers": [label([body]), label([body, "Last paragraph."])],
    }
    return {
        "title": "Sample",
        "full_text": [{"section_name": "Data", "paragraphs": [body, "Last paragraph."]}],
        "qas": [q],
    }


def test_disjoint_balanced_papers_with_multiple_annotators(monkeypatch, tmp_path):
    data = {str(i): sample(i, bool(i % 2)) for i in range(24)}
    data["0"]["qas"][0]["answers"][0]["answer"]["yes_no"] = True
    data["3"]["qas"][0]["answers"][0]["answer"]["evidence"] = ["No such paragraph"]
    monkeypatch.setattr(qasper, "load", lambda *_: data)
    used = set()
    for split in qasper.SPLITS:
        questions, keys, meta = qasper.tasks(tmp_path, split)
        ids = {m["paper"] for m in meta.values()}
        assert len(ids) == 10 and not used & ids and not {"0", "3"} & ids
        used.update(ids)
        assert sum(k["answer"] for k in keys.values()) == 5
        for qid, (ask, files) in questions.items():
            assert ask.endswith("Is it stated?") and "yes_no" not in ask
            assert files["paper.md"].endswith("[2] Last paragraph.\n")
            assert keys[qid]["references"] == [[1], [1, 2]]


@pytest.mark.parametrize("mode", single.MODES)
def test_reader_has_no_file_writes_or_execution(tmp_path, mode):
    job = single.setup(
        Paths(tmp_path, tmp_path / "profile"), "agy", mode, "Read", {"paper.md": "# Paper"}, "Nora"
    )
    assert job.member["name"] == "Nora" and job.member["environment"] == "standard"
    assert set(job.tools) - {"read_skill"} == {"read_material", "search_material"}
    assert ("read_skill" in job.tools) == (mode == "spur")


def test_supporting_paragraph_score_is_separate_from_answer():
    key = {"answer": False, "count": 4, "references": [[1, 3], [4]]}
    grade = qasper.grade(key, json.dumps({"answer": False, "evidence": [4]}))
    assert grade["pass"] and grade["evidence_f1"] == 1
    wrong = qasper.grade(key, json.dumps({"answer": True, "evidence": [3, 1]}))
    assert not wrong["pass"] and wrong["evidence_f1"] == 1
    partly = qasper.grade(key, json.dumps({"answer": False, "evidence": [1]}))
    assert partly["answer_pass"] and not partly["pass"] and partly["evidence_f1"] == pytest.approx(2 / 3)
    for indices in ([True], [4, 4], [0], [5], [], ["4"], [1.0], None):
        invalid = qasper.grade(key, json.dumps({"answer": False, "evidence": indices}))
        assert not invalid["pass"] and not invalid["format"]
    for text in ('{"answer":false,"answer":true,"evidence":[3]}', '{"answer":0,"evidence":[4]}', "No"):
        assert not qasper.grade(key, text)["answer_pass"]


def test_damaged_cache_fails_before_grading(tmp_path):
    (tmp_path / qasper.NAME).write_bytes(b"{}")
    with pytest.raises(ValueError, match="校验"):
        qasper.load(tmp_path)
