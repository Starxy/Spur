"""Researcher-visible evidence, numeric mismatches, objections and corrections."""

from spur import rooms
from spur.jobs import claim

from .test_followthrough import brief
from .test_teams import team as team
from .test_work import invoke, start, submit
from .test_work import lab as lab


def reviewed_sum(paths, lab, verdict="verified"):
    _, _, lead, writer, peer, _ = lab
    _, j = brief(paths, lab, expected_files=["sum.csv"], require_review=True)
    task = submit(j, "assign_task", "复算", member_id=writer)["id"]
    j.finish("done")
    w = start(paths, writer)
    invoke(w, "write_output", name="sum.csv", text="sum\n30\n")
    result = submit(w, "submit_result", "合计为 30", files=["sum.csv"], task_id=task)
    attachment = result["files"][0]["id"]
    w.finish("done")
    owner = start(paths, lead)
    request = submit(owner, "request_review", "独立核查", member_id=peer, artifact_ids=[attachment])
    owner.finish("done")
    review = start(paths, peer)
    assert invoke(review, "read_artifact", id=attachment)["text"] == "sum\n30\n"
    check = submit(review, "submit_result", "合计=30", task_id=request["id"], verdict=verdict)
    review.finish("done")
    return start(paths, lead), attachment, check["id"]


def test_reject_300_even_when_review_passed_and_render_the_same_30(paths, lab):
    j, artifact, _ = reviewed_sum(paths, lab)
    error = submit(j, "submit_report", "经复核，合计为 300。", "draft").get("error", "")
    assert "300" in error and "30" in error and "合计" in error
    assert not any(p["kind"] == "submit_report" for p in rooms.detail(j.path, lab[0])["posts"])
    good = submit(j, "submit_report", "本次合计={{合计}}。", "fixed")
    assert good["state"] == "submitted"
    assert submit(j, "submit_report", "本次合计={{合计}}。", "fixed")["duplicate"]
    assert submit(j, "submit_report", "本次合计=300。", "fixed").get("error")
    j.finish("done")
    assert claim(paths) is None
    report = rooms.detail(j.path, lab[0])["posts"][-1]
    assert report["body"] == "本次合计=30。"
    evidence = report["evidence"]
    assert evidence["status"] == "partial" and evidence["facts"][0]["source"]["id"] == artifact
    assert evidence["corrections"][0]["reported"] == "300"


def test_numeric_binding_uses_only_authorized_rows_and_records_provenance(paths, lab):
    key, form, _, writer, *_ = lab
    from spur.db import new_id
    from spur.models import Post

    root = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="给出合计",
        recipients=[writer],
    )
    rooms.send(paths.database, key, root)
    job = start(paths, writer)
    mid = form.members[1].materials[0]
    fact = {"label": "总数", "source": mid, "column": "value", "op": "sum", "unit": "台"}
    wrong = submit(job, "submit_result", "总数=300 台", facts=[fact], task_id=root.id)
    assert "为 30" in wrong["error"] and "data.csv" in wrong["error"]
    assert submit(job, "submit_result", "略去这项", task_id=root.id).get("error")
    args = {"task_id": root.id, "facts": [fact], "request_id": "v2"}
    result = submit(job, "submit_result", "总数={{总数}} 台。其他主张无须复算。", **args)
    assert result["state"] == "submitted"
    assert submit(
        job,
        "submit_result",
        "总数={{总数}} 台。其他主张无须复算。",
        **{**args, "facts": [{**fact, "op": "mean"}]},
    ).get("error")
    job.finish("done")
    report = rooms.detail(job.path, key)["posts"][-1]
    assert report["body"].startswith("总数=30 台")
    binding = report["evidence"]["facts"][0]
    assert binding["source"]["id"] == mid and binding["unit"] == "台" and binding["count"] == 2
    assert len(binding["source"]["sha256"]) == 64


def test_limited_report_preserves_a_rejected_number_without_certifying_it(paths, lab):
    j, _, _ = reviewed_sum(paths, lab)
    assert submit(j, "submit_report", "合计=300").get("error")
    assert not submit(j, "submit_report", "材料待澄清").get("id")
    result = submit(j, "submit_report", "暂缓使用", limitations="摘要与原表冲突，需要澄清单位")
    assert result["state"] == "submitted"
    j.finish("done")
    report = rooms.detail(j.path, lab[0])["posts"][-1]
    assert report["evidence"]["status"] == "limited"
    assert not report["evidence"]["corrections"][0]["corrected"]
    from spur import continuation
    from spur.db import transaction

    with transaction(j.path, write=False) as db:
        first = continuation.previous_report(db, report)
        assert first["limitations"] == "摘要与原表冲突，需要澄清单位"
        assert not {"corrections", "evidence"} & first.keys()
    from spur import service

    assert service.overview(j.path)["rooms"][0]["review_needed"] == 1


def test_peer_cannot_read_ungranted_measurements_or_claim_a_verdict_before_reading(paths, lab):
    _, form, _, _, *_ = lab
    _, job = brief(paths, lab)
    result = submit(
        job,
        "submit_report",
        "合计={{合计}}",
        facts=[
            {"label": "合计", "source": form.members[1].materials[0], "column": "value", "op": "sum"}
        ],
    )
    assert "授权" in result["error"] and "30" not in result["error"]
    assert submit(job, "submit_report", "合计={{合计}}").get("error")
    assert submit(job, "submit_report", "普通方法讨论")["state"] == "submitted"
    job.finish("done")
    assert rooms.detail(job.path, lab[0])["posts"][-1]["evidence"]["status"] == "unchecked"


def test_rows_units_immutable_outputs_and_ambiguous_data(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, _, _, writer, *_ = lab
    task = Post(
        native_tools=False, id=new_id(), revision=1, kind="assign_task", body="复算", recipients=[writer]
    )
    rooms.send(paths.database, key, task)
    job = start(paths, writer)

    def send(body, refs):
        return submit(job, "submit_result", body, task_id=task.id, files=["work.tsv"], facts=refs)

    spec = {
        "label": "均值",
        "source": "work.tsv",
        "column": "n",
        "op": "mean",
        "unit": "瓦",
        "rows": [1, 3],
        "digits": 2,
    }
    for data in ("n\tn\n3\t3", "n\n4\n5\n", "n\n1\n0\nNaN", "n\n1\n0\nInfinity"):
        invoke(job, "write_output", name="work.tsv", text=data)
        assert send("均值={{均值}} 瓦", [spec]).get("error")
    invoke(job, "write_output", name="work.tsv", text="n\n1.01\n600\n1.04")
    for changes in [
        {"rows": [1, 1]},
        {"rows": [0]},
        {"rows": [True]},
        {"digits": 10000},
        {"op": "run"},
        {"op": "cell"},
        {"column": "other"},
    ]:
        assert send("均值={{均值}} 瓦", [{**spec, **changes}]).get("error")
    assert "1.02" in send("均值=1.03 瓦", [spec])["error"]
    assert send("均值={{均值}} 瓦", [spec])["state"] == "submitted"
    job.finish("done")
    detail = rooms.detail(job.path, key)["posts"][-1]
    assert detail["body"] == "均值=1.02 瓦"
    assert detail["evidence"]["facts"][0]["source"]["id"] == detail["files"][0]["id"]
    assert detail["evidence"]["corrections"][0]["corrected"]


def test_only_a_delivered_later_review_of_the_same_version_can_settle_a_dispute(paths, lab):
    from spur import service

    owner, artifact, objection = reviewed_sum(paths, lab, "changes")
    key, _, lead, _, peer, _ = lab
    review = submit(owner, "request_review", "复查换算", member_id=peer, artifact_ids=[artifact])["id"]
    owner.finish("done")
    p = start(paths, peer)
    invoke(p, "read_artifact", id=artifact)
    accepted = submit(p, "submit_result", "已按同一单位复核", task_id=review, verdict="verified")["id"]
    p.finish("done")
    j = start(paths, lead)
    state = invoke(j, "list_tasks")
    assert state["delivery_check"]["changes_requested"] == ["sum.csv"]
    assert [x["id"] for x in state["reviews"]] == [objection, accepted]
    reason = {
        "objection_id": objection,
        "review_id": accepted,
        "reason": "两次计量单位已对齐，复核表与原表一致",
    }
    for bad in [
        {**reason, "reason": "   "},
        {**reason, "review_id": objection},
        {**reason, "objection_id": accepted},
    ]:
        assert submit(j, "submit_report", "复查完毕", resolutions=[bad]).get("error")
    answer = submit(j, "submit_report", "合计={{合计}}", resolutions=[reason])
    assert not answer["delivery_check"]["incomplete"]
    j.finish("done")
    posts = rooms.detail(j.path, key)["posts"]
    assert next(p for p in posts if p["id"] == objection)["review"]["verdict"] == "changes"
    assert posts[-1]["evidence"]["resolutions"] == [reason]
    assert not posts[-1]["delivery_check"]["changes_requested"]
    assert not service.overview(j.path)["rooms"][0]["review_needed"]


def test_new_mapping_only_invalidates_its_dependents_and_cannot_be_relabelled(paths, team):
    from spur import materials
    from spur.models import EditRoom

    from .test_goals import continue_form, offer
    from .test_teams import post
    from .test_teams import start as begin

    db, key, form, lead, *_ = team
    raw = materials.upload(db, "base.csv", b"x\n10\n20")["id"]
    old = materials.upload(db, "map.csv", b"weight\n1")["id"]
    form.members[0].materials.extend([raw, old])
    rooms.save(db, EditRoom(revision=1, **form.model_dump()), key)
    post(team, revision=2)
    j = begin(paths, lead)
    count = {"label": "记录数", "source": raw, "op": "count", "column": "x"}
    total = {"label": "入组合计", "source": raw, "op": "sum", "column": "x", "depends_on": [old]}
    body = "记录数={{记录数}}，入组合计={{入组合计}}。"
    report = submit(j, "submit_report", body, facts=[count, total])["id"]
    j.finish("done")
    fresh = materials.upload(db, "map.csv", b"weight\n0")["id"]
    form.members[0].materials.append(fresh)
    rooms.save(db, EditRoom(revision=2, **form.model_dump()), key)
    view = offer(team, report, revision=3)
    values = view["report"]["values"]
    assert [(x["label"], x["needs_recheck"]) for x in values] == [("记录数", False), ("入组合计", True)]
    assert values[1]["changes"][0]["replacement"] == fresh
    rooms.send(db, key, continue_form(view, report=True))
    owner = begin(paths, lead)
    assert owner.team["data"]["previous_work"]["report"]["values"] == values
    assert submit(owner, "submit_report", body, facts=[total]).get("error")
    assert submit(owner, "submit_report", body, facts=[{**total, "depends_on": [old, fresh]}]).get(
        "error"
    )
    assert submit(owner, "submit_report", body).get("error")
    assert submit(owner, "submit_report", body, facts=[{**total, "depends_on": [fresh]}])["id"]
    owner.finish("done")
    reports = [p for p in rooms.detail(db, key)["posts"] if p["kind"] == "submit_report"]
    assert reports[0]["evidence"]["facts"][1]["dependencies"][0]["id"] == old
    facts = {f["label"]: f for f in reports[1]["evidence"]["facts"]}
    assert (
        facts["记录数"]["inherited_from"] == report
        and facts["入组合计"]["dependencies"][0]["id"] == fresh
    )
    assert reports[-1]["evidence"]["status"] == "partial"


def test_a_mistyped_material_id_gives_an_authorized_retry_not_an_implicit_read(paths, lab):
    from spur import materials
    from spur.db import new_id
    from spur.models import Post

    key, form, _, writer, *_ = lab
    private = materials.upload(paths.database, "private.txt", b"privileged")
    task = Post(
        native_tools=False, id=new_id(), revision=1, kind="assign_task", body="取证", recipients=[writer]
    )
    rooms.send(paths.database, key, task)
    job = start(paths, writer)
    correct = form.members[1].materials[0]
    for bad in (correct[:19] + correct[20:], private["id"]):
        error = invoke(job, "read_material", id=bad)
        assert error["authorized"] == [{"id": correct, "name": "data.csv"}]
        assert "error" in error and "text" not in error
        assert "private" not in str(error) and private["id"] not in str(error)
    assert invoke(job, "read_material", id=correct)["text"] == "value\n10\n20\n"


def repeated_returns(paths, lab, last_rows):
    _, form, lead, writer, *_ = lab
    _, j = brief(paths, lab)
    ids = []
    for i, selected in enumerate(([1, 2], last_rows)):
        task = submit(j, "assign_task", f"第{i + 1}次核对", member_id=writer)["id"]
        j.finish("done")
        w = start(paths, writer)
        ref = {
            "label": "合计",
            "source": form.members[1].materials[0],
            "column": "value",
            "op": "sum",
            "rows": selected,
        }
        ids.append(submit(w, "submit_result", "合计={{合计}}", task_id=task, facts=[ref])["id"])
        w.finish("done")
        j = start(paths, lead)
    return j, ids


def test_identical_reports_support_one_numeric_claim_even_after_repeated_work(paths, lab):
    j, ids = repeated_returns(paths, lab, [])
    assert "数字冲突" in submit(j, "submit_report", "合计=300", limitations="未核对原表")["error"]
    assert submit(j, "submit_report", "合计=30")["id"]
    j.finish("done")
    saved = rooms.detail(j.path, lab[0])["posts"][-1]["evidence"]
    assert saved["corrections"][0]["corrected"]
    assert saved["facts"][0]["via"] == ids[-1]
    assert saved["facts"][0]["other_returns"] == [{"via": ids[0], "value": "30", "unit": ""}]


def test_divergent_returns_need_a_visible_choice_or_an_explicit_limit(paths, lab):
    j, ids = repeated_returns(paths, lab, [1])
    assert "不同" in submit(j, "submit_report", "合计为30")["error"]
    ref = {"label": "合计", "via": ids[0], "reason": "本轮计算两行，第二次只取第一行"}
    for bad in [{**ref, "via": "a" * 32}, {**ref, "reason": "   "}, {**ref, "label": "未知"}]:
        assert submit(j, "submit_report", "合计={{合计}}", citations=[bad]).get("error")
    assert submit(j, "submit_report", "合计={{合计}}", citations=[ref])["id"]
    j.finish("done")
    report = rooms.detail(j.path, lab[0])["posts"][-1]
    assert report["body"] == "合计=30"
    assert report["evidence"]["facts"][0]["choice"] == ref["reason"]
    assert report["evidence"]["facts"][0]["other_returns"][0]["value"] == "10"


def test_dispute_can_be_returned_without_inventing_an_agreement(paths, lab):
    j, ids = repeated_returns(paths, lab, [1])
    assert submit(j, "submit_report", "合计=30 或合计=10", limitations="需确认纳入范围")["id"]
    j.finish("done")
    report = rooms.detail(j.path, lab[0])["posts"][-1]
    assert report["delivery_check"]["incomplete"]
    assert not report["evidence"]["facts"]


def test_markdown_and_common_total_aliases_do_not_hide_conflicts(paths, lab):
    j, _, _ = reviewed_sum(paths, lab)
    for text in [
        "**合计**：300",
        "合计为 **300**",
        "合计 = `300`",
        "总计=300",
        "合计=3.00e2",
        "合计为 −30",
        "合计 3,000.00 台",
        '{"合计":"300"}',
    ]:
        assert "数字冲突：" in submit(j, "submit_report", text)["error"]
    assert submit(j, "submit_report", "**合计**：30")["id"]


def test_plain_numeric_claims_remain_bound_over_multiple_selected_reports(paths, team):
    from spur import materials
    from spur.models import EditRoom

    from .test_goals import continue_form, offer
    from .test_teams import post
    from .test_teams import start as begin

    db, key, form, lead, *_ = team
    raw = materials.upload(db, "bench.csv", b"x\n10\n20")["id"]
    form.members[0].materials.append(raw)
    rooms.save(db, EditRoom(revision=1, **form.model_dump()), key)
    post(team, revision=2)
    j = begin(paths, lead)
    metric = {"label": "通道合计", "source": raw, "op": "sum", "column": "x"}
    first = submit(j, "submit_report", "通道合计=30", facts=[metric])["id"]
    j.finish("done")

    rooms.send(db, key, continue_form(offer(team, first, revision=2), report=True))
    owner = begin(paths, lead)
    assert "数字冲突" in submit(owner, "submit_report", "通道合计=300")["error"]
    second = submit(owner, "submit_report", "通道合计=30")["id"]
    owner.finish("done")

    fresh = materials.upload(db, "bench.csv", b"x\n10\n25")["id"]
    form.members[0].materials.append(fresh)
    rooms.save(db, EditRoom(revision=2, **form.model_dump()), key)
    view = offer(team, second, revision=3)
    assert view["report"]["values"][0]["needs_recheck"]
    rooms.send(db, key, continue_form(view, report=True))
    owner = begin(paths, lead)
    assert "新版本" in submit(owner, "submit_report", "通道合计为 30")["error"]
    assert submit(owner, "submit_report", "通道合计为 35", facts=[{**metric, "source": fresh}])["id"]
    owner.finish("done")
    history = [p for p in rooms.detail(db, key)["posts"] if p["kind"] == "submit_report"]
    assert history[1]["evidence"]["facts"][0]["inherited_from"] == first
    assert history[1]["evidence"]["corrections"][0]["corrected"]
    assert history[2]["evidence"]["status"] == "partial"


def test_a_ratio_numerator_is_not_a_claim_and_a_final_json_literal_is(paths, lab):
    owner, _, _ = reviewed_sum(paths, lab)
    formula = "合计=60 / 2，复算也得到合计=10+20。"
    assert "数字冲突" in submit(owner, "submit_report", formula + '\n{"合计":300}')["error"]
    assert submit(owner, "submit_report", formula + '\n{"合计":30}')["state"] == "submitted"
    owner.finish("done")
    saved = rooms.detail(owner.path, lab[0])["posts"][-1]["evidence"]
    assert [c["reported"] for c in saved["corrections"]] == ["300"]
    assert saved["facts"][0]["value"] == "30"


def test_report_can_use_the_original_decimal_but_not_an_invented_extra_digit(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, _, _, writer, *_ = lab
    task = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="留一核对",
        recipients=[writer],
    )
    rooms.send(paths.database, key, task)
    job = start(paths, writer)
    invoke(job, "write_output", name="data.csv", text="worst\n2.090909090909\n")
    spec = {"label": "looB", "source": "data.csv", "column": "worst"}
    args = {"files": ["data.csv"], "facts": [spec], "task_id": task.id}
    bad = submit(job, "submit_result", '{"looB": 2.090909090908}', **args)
    assert "数字冲突" in bad["error"]
    body = 'looB=23/11，约为 {{looB}}。\n{"looB":2.090909090909}'
    assert submit(job, "submit_result", body, **args)["id"]
    job.finish("done")
    saved = rooms.detail(job.path, key)["posts"][-1]
    assert "约为 2.090909。" in saved["body"]
    assert saved["evidence"]["facts"][0]["precise_values"] == ["2.090909090909"]
    assert saved["evidence"]["corrections"][0]["corrected"]


def test_overlapping_labels_never_apply_a_subtotal_to_the_overall_total(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, form, _, writer, *_ = lab
    task = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="核对分组",
        recipients=[writer],
    )
    rooms.send(paths.database, key, task)
    job = start(paths, writer)
    total = {"label": "合计", "source": form.members[1].materials[0], "column": "value", "op": "sum"}
    part = {**total, "label": "甲组合计", "rows": [1]}
    args = {"task_id": task.id, "facts": [total, part]}
    assert "甲组合计" in submit(job, "submit_result", "合计=30，甲组合计=11", **args)["error"]
    assert submit(job, "submit_result", "合计=30，甲组合计=10", **args)["id"]


def test_unused_optional_text_is_omitted_and_cannot_hide_a_numeric_conflict(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, form, _, writer, *_ = lab
    task = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="检查合计",
        recipients=[writer],
    )
    rooms.send(paths.database, key, task)
    job = start(paths, writer)
    ref = {"label": "合计", "source": form.members[1].materials[0], "column": "value", "op": "sum"}
    args = {"task_id": task.id, "facts": [ref], "request_id": "fix"}
    blank = {"limitations": " ", "verdict": ""}
    assert "数字冲突" in submit(job, "submit_result", "合计=300", **args, **blank)["error"]
    assert "冲突" in submit(job, "submit_result", "未核对", task_id=task.id, **blank)["error"]
    assert submit(job, "submit_result", "合计=30", **args, **blank)["id"]
    assert submit(job, "submit_result", "合计=30", **args)["duplicate"]
    job.finish("done")
    saved = rooms.detail(job.path, key)["posts"][-1]
    assert saved["evidence"]["status"] == "partial"
    assert not saved.get("review") and not saved["delivery_check"]["incomplete"]


def test_unresolved_mapping_survives_a_limited_report_without_republishing_the_old_value(paths, team):
    from spur import materials
    from spur.models import EditRoom

    from .test_goals import continue_form, offer
    from .test_teams import post
    from .test_teams import start as begin

    db, key, form, lead, *_ = team
    old = materials.upload(db, "signal.csv", b"x\n10\n20")["id"]
    form.members[0].materials.append(old)
    rooms.save(db, EditRoom(revision=1, **form.model_dump()), key)
    post(team, revision=2)
    job = begin(paths, lead)
    ref = {"label": "净增益", "source": old, "column": "x", "op": "sum"}
    first = submit(job, "submit_report", "净增益={{净增益}}", facts=[ref])["id"]
    job.finish("done")

    latest = materials.upload(db, "signal.csv", b"x\n2\n3")["id"]
    form.members[0].materials.append(latest)
    rooms.save(db, EditRoom(revision=2, **form.model_dump()), key)
    rooms.send(db, key, continue_form(offer(team, first, revision=3), report=True))
    job = begin(paths, lead)
    limited = submit(job, "submit_report", "请先确定修订范围", limitations="等待选择新版")["id"]
    job.finish("done")

    view = offer(team, limited, revision=3)
    assert view["report"]["needs_recheck"] == ["净增益"]
    assert not view["report"].get("values")
    rooms.send(db, key, continue_form(view, report=True))
    job = begin(paths, lead)
    carried = job.team["data"]["previous_work"]["report"]
    assert carried["needs_recheck"] == ["净增益"] and "净增益=30" not in str(carried)
    assert "新版本" in submit(job, "submit_report", "净增益=30", facts=[ref])["error"]
    assert "新版本" in submit(job, "submit_report", "净增益=30")["error"]
    answer = submit(job, "submit_report", "净增益=5", facts=[{**ref, "source": latest}])
    assert not answer["delivery_check"]["incomplete"]
    job.finish("done")
    assert not offer(team, answer["id"], revision=3)["report"].get("needs_recheck")


def test_an_example_identifier_does_not_overwrite_a_named_measurement(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, _, _, writer, *_ = lab
    root = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="核对数量",
        recipients=[writer],
    )
    rooms.send(paths.database, key, root)
    job = start(paths, writer)
    invoke(job, "write_output", name="mapping.csv", text="count\n60\n")
    spec = {"label": "合法映射", "source": "mapping.csv", "column": "count"}
    args = {"task_id": root.id, "files": ["mapping.csv"], "facts": [spec]}
    example = "以合法映射 `13254687` 为例，次日分数改变。"
    assert "数字冲突" in submit(job, "submit_result", example + "合法映射为 61 个。", **args)["error"]
    assert submit(job, "submit_result", example + "合法映射共 60 个。", **args)["state"] == "submitted"
    job.finish("done")
    saved = rooms.detail(job.path, key)["posts"][-1]["evidence"]
    assert [c["reported"] for c in saved["corrections"]] == ["61"]
    assert saved["facts"][0]["value"] == "60"


def test_difference_of_two_named_measurements_is_not_either_value(paths, lab):
    from spur.db import new_id
    from spur.models import Post

    key, _, _, writer, *_ = lab
    root = Post(
        native_tools=False,
        id=new_id(),
        revision=1,
        kind="assign_task",
        body="比较新旧",
        recipients=[writer],
    )
    rooms.send(paths.database, key, root)
    job = start(paths, writer)
    invoke(job, "write_output", name="scores.csv", text="old,new\n408,400\n")
    args = {
        "task_id": root.id,
        "files": ["scores.csv"],
        "facts": [
            {"label": "LOld", "source": "scores.csv", "column": "old"},
            {"label": "LNew", "source": "scores.csv", "column": "new"},
        ],
    }
    derived = "LNew−LOld = −8 分，LOld - LNew = 8 分。"
    wrong = submit(job, "submit_result", derived + "LOld=409，LNew=400", **args)
    assert "LOld 写作 409" in wrong["error"]
    body = "LOld=408，LNew=400。" + derived
    assert submit(job, "submit_result", body, **args)["state"] == "submitted"
