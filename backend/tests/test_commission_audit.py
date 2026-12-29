import json

import pytest

from benchmark.commission_audit import compare, measure
from spur import rooms
from spur.db import transaction

from .test_autonomy import challenge, delegate, group, response
from .test_library import library
from .test_teams import invoke, post, start, submit


def test_compare_uses_per_session_final_receipts_and_actual_post_sources(paths):
    team = group(paths, n=1)
    db, room_id, _, lead, peer = team
    post(team, body="材料只供团队核查")
    old = start(paths, lead)
    assert submit(old, "submit_report", "上次建议")["id"]
    old.usage = {"totalTokens": 70}
    old.finish("done")
    root, _, current = delegate(paths, team, verified=True)
    records = rooms.detail(db, room_id)["posts"]
    seq = next(p["seq"] for p in records if p["id"] == root.id)
    with pytest.raises(ValueError, match="正式报告"):
        compare(db, [1], [seq])
    request = challenge(current, [peer])["questions"][0]["message_id"]
    current.usage = {"totalTokens": 20}
    current.finish("done")
    other = start(paths, peer)
    answer = submit(other, "reply_message", "要求修改分母", message_id=request, stance="revise")["id"]
    other.usage = {"totalTokens": 55}
    other.finish("done")
    final = start(paths, lead)
    assert submit(
        final, "submit_report", "修改了分母，共同样本={{共同样本}}", review_actions=[response(answer)]
    )["id"]
    final.usage = {"totalTokens": 80}
    final.finish("done")
    result = compare(db, [1], [seq])
    assert "只供团队" not in json.dumps(result, ensure_ascii=False) and root.id not in str(result)
    assert not result["same_members_models_efforts_and_materials"]
    assert result["before"]["last_total_tokens_per_session_summed"] == 70
    new = result["after"]
    assert new["sessions"] == 2 and new["deliveries"] == 5
    assert new["last_total_tokens_per_session_summed"] == 135
    assert new["codex_last_totals"] == 80 and new["agy_prompt_receipts"] == [None, 55]
    assert new["draft_links_by_relation"] == {"cited": 2}
    assert new["review_rounds"] == new["peer_replies"] == 1 and new["review_actions"] == {"change": 1}
    assert new["agent_assignments"] == 1 and new["researcher_posts"] == 1
    assert new["verified_material_cells"] == 2
    assert new["bound_report_values"] == 1
    assert sum(new["automatic_drafts"].values()) == 3 and new["drafts_with_citations"] == 1
    with pytest.raises(ValueError, match="相互独立"):
        compare(db, [seq], [seq])
    with pytest.raises(ValueError, match="起始序号"):
        compare(db, [1], [seq + 1])
    with pytest.raises(ValueError, match="转引数字"), transaction(db) as conn:
        conn.execute("""UPDATE report_evidence SET details_json=json_set(details_json,'$.facts[0].value','13')
            WHERE post_id IN (SELECT report_id FROM plan_reports)""")
        measure(conn, [seq])
    with pytest.raises(ValueError, match="文件行"), transaction(db) as conn:
        conn.execute("""UPDATE report_evidence SET details_json=json_set(details_json,'$.facts[0].file_lines[0]',5)
            WHERE post_id IN (SELECT id FROM room_posts WHERE kind='submit_result')""")
        measure(conn, [seq])
    with transaction(db) as conn:
        conn.execute("UPDATE plan_reports SET actions_json='[]'")
    with pytest.raises(ValueError, match="一一对应"):
        compare(db, [1], [seq])
    with transaction(db) as conn:
        conn.execute(
            "UPDATE memory_drafts SET sources_json=json_set(sources_json,'$[0].sha256','bad') WHERE json_array_length(sources_json)>0"
        )
    with pytest.raises(ValueError, match="草稿来源"):
        compare(db, [1], [seq])


def test_audit_checks_search_receipts_and_originals_without_exposing_text(paths):
    team, versions, _, _ = library(paths, count=2)
    db, _, _, author, _ = team
    for i in range(2):
        post(team)
        job = start(paths, author)
        if i:
            assert invoke(job, "search_library", terms=["轨迹"])["total_hits"] == 2
            assert invoke(
                job,
                "record_finding",
                kind="finding",
                body="核查原件",
                material_id=versions[0]["id"],
                quote="轨迹1000",
                request_id="quote",
            )["id"]
        assert submit(job, "submit_report", "阅毕")["id"]
        job.finish("done")
    result = compare(db, [1], [3])
    assert result["same_members_models_efforts_and_materials"]
    assert result["after"]["library_hits_by_field"] == {"text": 2}
    assert result["after"]["verified_material_quotes"] == 1
    assert result["after"]["last_total_tokens_per_session_summed"] is None
    assert all(m["id"] not in str(result) for m in versions)
    with transaction(db) as conn:
        conn.execute("UPDATE materials SET extracted='' WHERE id=?", (versions[1]["id"],))
    with pytest.raises(ValueError, match="复现"):
        compare(db, [1], [3])
    with transaction(db) as conn:
        conn.execute("UPDATE research_runs SET payload_json='{}'")
    with pytest.raises(ValueError, match="记录摘要"):
        compare(db, [1], [3])
