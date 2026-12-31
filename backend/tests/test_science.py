"""A claim is not certified by an exact number, a matching quote or a reviewer."""

import json

import pytest

from spur import antigravity, autonomy, bridge, claim_review, collaboration, materials, native, rooms
from spur.db import Problem, encode, new_id, transaction
from spur.models import EditRoom

from .test_goals import continue_form, offer
from .test_library import library
from .test_teams import invoke, post, start, submit
from .test_teams import team as team

HYPOTHESIS = {
    "label": "transfer",
    "statement": "方法可以跨站点迁移。",
    "alternative": "站点使用相同设备导致表现相似。",
    "test": "更换设备后再次按站点留出。",
}


def statement(source, **changes):
    return {
        "label": "gain",
        "statement": "改善来自方法。",
        "comparison": "只改方法",
        "population": "外部站点",
        "basis": [
            {
                "source": source,
                "quote": "method A",
                "study": "10.1234/stations",
                "version": "预印本图 2",
                "population": "开发站点",
                "comparison": "方法与设备同时改变",
                "relation": "supports",
                "reason": "两项改变后的差值为 0.007",
            }
        ],
        **changes,
    }


def solo(paths, team):
    _, _, form, _, reviewer, _ = team
    root = post(team, kind="assign_task", recipients=[reviewer])
    job = start(paths, reviewer)
    return job, root.id, form.members[1].materials[0]


def complete(paths, team):
    job, task, mid = solo(paths, team)
    result = submit(
        job,
        "submit_result",
        "改善来自方法。未共享的解释。",
        task_id=task,
        hypotheses=[HYPOTHESIS],
        claims=[statement(mid, hypothesis="transfer")],
    )
    job.finish("done")
    return result["id"]


def test_scope_difference_survives_correct_number_and_exact_quote(paths, team):
    path, key, _, _, reviewer, _ = team
    ref = complete(paths, team)
    saved = rooms.detail(path, key)["posts"][-1]["evidence"]
    assert saved["status"] == "unchecked" and saved["facts"] == []
    info = saved["science"]
    assert info["hypotheses"][0]["alternative"] == HYPOTHESIS["alternative"]
    record = info["claims"][0]
    assert record["needs_review"]
    basis = record["basis"][0]
    assert basis["differences"] == ["研究对象", "比较条件"]
    assert basis["source"]["line"] == 1 and basis["source"]["start"] == 0
    assert basis["source"]["sha256"] == materials.digest(b"method A")
    view = offer(team, ref, recipient=reviewer, brief=False)
    assert "method A" not in encode(view["report"]["science"])
    assert not view["report"]["science"]["claims"][0]["changes"]


def test_bad_bindings_are_atomic_idempotent_and_optional(paths, team):
    job, task, mid = solo(paths, team)
    wrong = team[2].members[2].materials[0]
    claim = statement(mid)
    for data in (
        {"claims": [statement(wrong)]},
        {"claims": [statement(mid, statement="新结论")]},
        {"claims": [statement(mid, hypothesis="missing")]},
        {"claims": [statement(mid, depends_on=[wrong])]},
        {"claims": [claim, claim]},
        {"claims": [statement(mid, basis=[dict(claim["basis"][0], quote="fabrication")])]},
        {"claims": [statement(mid, basis=[dict(claim["basis"][0], relation="verified")])]},
        {"hypotheses": [HYPOTHESIS, HYPOTHESIS]},
        {"claims": [None]},
        {"assessment": "supports"},
    ):
        assert "error" in submit(job, "submit_result", claim["statement"], "trial", task_id=task, **data)
    assert len(rooms.detail(team[0], team[1])["posts"]) == 1
    args = dict(task_id=task, claims=[claim])
    assert submit(job, "submit_result", claim["statement"], "trial", **args)["state"] == "submitted"
    assert submit(job, "submit_result", claim["statement"], "trial", **args)["duplicate"]
    claim["limits"] = "新限制"
    assert "error" in submit(job, "submit_result", claim["statement"], "trial", **args)
    job.finish("done")
    job, task, _ = solo(paths, team)
    submit(job, "submit_result", "普通改稿", task_id=task)
    job.finish("done")
    assert "science" not in rooms.detail(team[0], team[1])["posts"][-1]["evidence"]


def test_experiment_receipt_must_succeed_in_this_session(paths, team):
    job, task, mid = solo(paths, team)
    key = new_id()
    with transaction(job.path) as db:
        db.execute(
            "INSERT INTO experiments VALUES(?,?,?,?,?,?,?,?)",
            (
                key,
                job.session,
                job.id,
                "try",
                "test.py",
                "1" * 64,
                "today",
                encode({"exit_code": 1, "stdout": "method A"}),
            ),
        )
    args = dict(task_id=task, claims=[statement(key, depends_on=[mid])])
    assert "error" in submit(job, "submit_result", "改善来自方法。", **args)
    with transaction(job.path) as db:
        db.execute(
            "UPDATE experiments SET result_json=?", (encode({"exit_code": 0, "stdout": "method A"}),)
        )
    assert "id" in submit(job, "submit_result", "改善来自方法。", **args)
    job.finish("done")
    item = rooms.detail(team[0], team[1])["posts"][-1]["evidence"]["science"]["claims"][0]
    assert item["basis"][0]["source"]["script_sha256"] == "1" * 64
    job, task, _ = solo(paths, team)
    assert "error" in submit(job, "submit_result", "改善来自方法。", **{**args, "task_id": task})


def test_citation_of_peer_has_no_access_to_peer_inputs(paths, team):
    path, key, form, lead, peer, _ = team
    post(team)
    owner = start(paths, lead)
    task = submit(owner, "assign_task", member_id=peer)["id"]
    owner.finish("done")
    job = start(paths, peer)
    private = form.members[1].materials[0]
    ref = submit(job, "submit_result", "改善来自方法。", task_id=task, claims=[statement(private)])["id"]
    job.finish("done")
    owner = start(paths, lead)
    assert "method A" not in native.prompt(owner, []) and private not in native.prompt(owner, [])
    assert owner.team["data"]["evidence"]["claims"] == [
        {"statement": "改善来自方法。", "needs_review": True}
    ]
    assert "预印本图" not in native.prompt(owner, [])
    with transaction(path, write=False) as db:
        post_data = {"id": ref, "sender_id": peer, "kind": "submit_result", "body": "改善来自方法。"}
        assert not autonomy.signals(db, [post_data], {})
    assert "error" in submit(owner, "submit_report", "改善来自方法。", claims=[statement(private)])
    claim = statement(ref)
    claim["basis"][0]["quote"] = "改善来自方法。"
    assert "id" in submit(owner, "submit_report", claim["statement"], claims=[claim])
    owner.finish("done")
    data = rooms.detail(path, key)["posts"][-1]["evidence"]["science"]
    assert data["claims"][0]["basis"][0]["source"]["kind"] == "post"


@pytest.mark.parametrize("choice", ["skip", "pending", "revised"])
def test_supplements_do_not_silently_rewrite_or_confirm_old_assertions(paths, team, choice):
    path, key, form, _, reviewer, _ = team
    ref = complete(paths, team)
    before = rooms.detail(path, key)["posts"][-1]["evidence"]
    extra = materials.upload(path, "方法.txt", b"method B")
    other = materials.upload(path, "appendix.txt", b"10.1234/stations published version")
    noise = materials.upload(path, "unrelated.txt", b"other methods")
    assert "affected_claims" not in rooms.detail(path, key)["posts"][-1]
    form.members[1].materials.extend([extra["id"], other["id"], noise["id"]])
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    current = rooms.detail(path, key)["posts"][-1]
    assert current["affected_claims"] == ["gain"] and current["evidence"] == before
    view = offer(team, ref, 2, reviewer, False)
    changed = view["report"]["science"]["claims"][0]["changes"]
    assert {c["id"] for c in changed} == {extra["id"], other["id"]}
    follow = continue_form(view, report=choice != "skip")
    rooms.send(path, key, follow)
    job = start(paths, reviewer)
    assert ("transfer" in native.prompt(job, [])) == (choice != "skip")
    args = {}
    if choice == "revised":
        claim = statement(extra["id"], change="更正设备定义", depends_on=[other["id"]])
        claim["basis"][0]["quote"] = "method B"
        args["claims"] = [claim]
    assert "id" in submit(job, "submit_result", "改善来自方法。", task_id=follow.id, **args)
    job.finish("done")
    posts = rooms.detail(path, key)["posts"]
    assert posts[1]["evidence"] == before
    assert "affected_claims" not in posts[1]
    science = posts[-1]["evidence"].get("science", {})
    assert bool(science.get("pending")) == (choice == "pending")
    if choice == "revised":
        assert science["claims"][0]["previous_report"] == ref


def test_independent_review_is_a_new_restricted_assignment(paths, team):
    path, key, form, _, author, checker = team
    ref = complete(paths, team)
    doc = form.members[1].materials[0]
    old = form.members[2].materials[0]
    form.members[2].materials.append(doc)
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    review = claim_review.Request(
        id=new_id(), revision=2, reviewer=checker, materials=[doc], statement="改善来自方法。"
    )
    for update in (
        {"reviewer": author},
        {"revision": 1},
        {"materials": [doc, doc]},
        {"materials": [new_id()]},
        {"statement": "不是报告里的话"},
        {"python": True},
    ):
        with pytest.raises(Problem):
            claim_review.request(path, key, ref, review.model_copy(update=update))
    assert claim_review.request(path, key, ref, review)["id"] == review.id
    assert claim_review.request(path, key, ref, review)["duplicate"]
    with pytest.raises(Problem):
        claim_review.request(path, key, ref, review.model_copy(update={"materials": [old]}))
    job = start(paths, checker)
    assert job.materials == [doc] and not job.native_tools and not job.directory
    assert not job.member["instructions"] and not job.servers and not job.handoff
    assert set(job.tools) == {"read_material", "list_tasks", "submit_result"}
    schemas = {
        t["name"]: t["inputSchema"]
        for t in bridge.handle(job.path, job.ticket, "tools/list", {})["tools"]
    }
    assert "assessment" in schemas["submit_result"]["required"]
    assert "verdict" not in schemas["submit_result"]["properties"]
    guide = antigravity.tool_guide(job)
    assert "assessment" in guide
    record = schemas["submit_result"]["properties"]["hypotheses"]["items"]
    assert all(value in guide for value in record["properties"]["status"]["enum"])
    prompt = native.prompt(job, [])
    assert "改善来自方法。" in prompt
    for private in ("核对版本", "未共享", "预印本图", "transfer", old, ref):
        assert private not in prompt
    assert "error" in invoke(job, "read_material", id=old)
    assert "error" in submit(job, "submit_result", task_id=review.id)
    args = dict(task_id=review.id, assessment="contradicts")
    assert not invoke(job, "read_material", id=doc, offset=100)["text"]
    assert "error" in submit(job, "submit_result", "设备差异。", **args)
    assert invoke(job, "read_material", id=doc)["text"] == "method A"
    assert "id" in submit(job, "submit_result", "设备差异。", **args)
    job.finish("done")
    posts = rooms.detail(path, key)["posts"]
    assert posts[-1]["evidence"]["science"]["assessment"] == "contradicts"
    selection = posts[-2]["research_goal"]["selection"]["claim_review"]
    assert selection["source_report_id"] == ref
    assert posts[-1]["review"] is None and "continued_by" not in posts[1]


def test_review_keeps_selected_library_versions_searchable_without_mounting_them(paths):
    team, versions, direct, _ = library(paths, 3)
    path, key, _, reviewer, author = team
    request = post(team, kind="assign_task", recipients=[author])
    job = start(paths, author)
    ref = submit(job, "submit_result", "改善来自方法。", task_id=request.id)["id"]
    job.finish("done")
    selected = versions[1]["id"]
    review = claim_review.Request(
        id=new_id(), revision=1, reviewer=reviewer, materials=[selected], statement="改善来自方法。"
    )
    claim_review.request(path, key, ref, review)
    job = start(paths, reviewer)
    assert not job.materials and job.member["library"] == [selected]
    assert set(job.tools) == {
        "list_tasks",
        "submit_result",
        "read_material",
        "search_material",
        "search_library",
    }
    hits = invoke(job, "search_library", terms=["Calibration"])
    assert hits["scope_count"] == 1 and hits["results"][0]["id"] == selected
    assert "error" in invoke(job, "read_material", id=direct["id"])
    assert "error" in invoke(job, "read_material", id=versions[0]["id"])
    assert "轨迹1001" in invoke(job, "read_material", id=selected)["text"]
    with transaction(path, write=False) as db:
        scope = json.loads(
            db.execute("SELECT scope_json FROM context_receipts WHERE turn_id=?", (job.id,)).fetchone()[
                0
            ]
        )
        assert not scope["materials"] and [m["id"] for m in scope["library"]] == [selected]


def test_library_supplement_is_compared_with_all_previously_granted_versions(paths):
    team, versions, _, _ = library(paths, 255)
    path, key, form, owner, _ = team
    post(team)
    job = start(paths, owner)
    claim = statement(versions[0]["id"])
    claim["basis"][0]["quote"] = "轨迹1000"
    ref = submit(job, "submit_report", claim["statement"], claims=[claim])["id"]
    job.finish("done")
    extra = materials.upload(path, "记录.md", "最新一版".encode())["id"]
    form.members[0].library.append(extra)
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    view = offer(team, ref, 2)
    assert view["report"]["science"]["claims"][0]["changes"] == [{"id": extra, "reason": "同名新版本"}]
    assert extra not in view["materials"]
    assert rooms.detail(path, key)["posts"][-1]["affected_claims"] == ["gain"]


def test_unresolved_claim_tracks_further_editions_until_rechecked(paths, team):
    path, key, form, _, author, _ = team
    ref = complete(paths, team)

    def supplement(version, text):
        mid = materials.upload(path, "方法.txt", text)["id"]
        form.members[1].materials.append(mid)
        rooms.save(path, EditRoom(revision=version, **form.model_dump()), key)
        return mid

    def respond(view, *claims):
        task = continue_form(view, report=True)
        rooms.send(path, key, task)
        job = start(paths, author)
        result = submit(
            job,
            "submit_result",
            "改善来自方法。" if claims else "等待校准。",
            task_id=task.id,
            claims=list(claims),
        )
        job.finish("done")
        return result["id"]

    second = supplement(1, b"method B")
    pending = respond(offer(team, ref, 2, author, False))
    third = supplement(2, b"method C")
    next_step = offer(team, pending, 3, author, False)
    changes = next_step["report"]["science"]["pending"][0]["changes"]
    assert {c["id"] for c in changes} == {second, third}
    partial = statement(second, change="仅核对第二版")
    partial["basis"][0]["quote"] = "method B"
    again = respond(next_step, partial)
    view = offer(team, again, 3, author, False)
    assert view["report"]["science"]["pending"]
    full = statement(third, change="两项更正均已核对", depends_on=[second])
    full["basis"][0]["quote"] = "method C"
    respond(view, full)
    assert "pending" not in rooms.detail(path, key)["posts"][-1]["evidence"]["science"]


def test_embedded_schemas_have_no_dangling_reference():
    for tool in ("submit_report", "submit_result", "reply_message"):
        fields = collaboration.describe(tool)["inputSchema"]["properties"]
        assert "assessment" not in fields
        assert "$ref" not in json.dumps(fields["claims"])
        assert "source" in fields["claims"]["items"]["properties"]["basis"]["items"]["required"]


@pytest.mark.parametrize("share", [True, False])
def test_only_researcher_selected_review_body_reaches_author(paths, team, share):
    path, key, form, _, author, checker = team
    ref = complete(paths, team)
    hidden = form.members[2].materials[0]
    review = claim_review.Request(
        id=new_id(), revision=1, reviewer=checker, materials=[hidden], statement="改善来自方法。"
    )
    claim_review.request(path, key, ref, review)
    checking = start(paths, checker)
    assert invoke(checking, "read_material", id=hidden)["text"] == "export Q47"
    result = submit(
        checking,
        "submit_result",
        "存在仪器差异。",
        task_id=review.id,
        assessment="partial",
        limitations="仍需异地观察。",
    )["id"]
    checking.finish("done", answer="不对外分享的会话内容。")
    with pytest.raises(Problem, match="从被复核"):
        offer(team, result, 1, checker, False)
    before = offer(team, ref, 1, author, False)
    assert before["notes"][0]["kind"] == "claim_review"
    assert "部分支持" in before["notes"][0]["body"]
    assert "仍需异地观察" in before["notes"][0]["body"]
    assert hidden not in encode(before)
    follow = continue_form(before, report=True, notes=[result] if share else [])
    rooms.send(path, key, follow)
    owner = start(paths, author)
    text = native.prompt(owner, [])
    assert ("存在仪器差异" in text) is share
    assert all(private not in text for private in (hidden, "export Q47", "不对外分享"))
    claim = statement(result)
    claim["basis"][0]["quote"] = "存在仪器差异。"
    sent = submit(owner, "submit_result", "改善来自方法。", task_id=follow.id, claims=[claim])
    assert ("id" in sent) is share
    if not share:
        sent = submit(owner, "submit_result", "仍有缺口。", task_id=follow.id)
    owner.finish("done")
    form.members[2].materials.clear()
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    later = offer(team, sent["id"], 2, author, False)
    assert bool(later["restriction"]) is share


def test_peer_changes_are_traced_only_through_quoted_claim_without_sharing_grants(paths, team):
    path, key, form, lead, peer, _ = team
    private = form.members[1].materials[0]

    def work(owner, material, quote, *, revision=False):
        task = submit(owner, "assign_task", member_id=peer)["id"]
        owner.finish("done")
        agent = start(paths, peer)
        bound = statement(material)
        bound["basis"][0]["quote"] = quote
        msg = submit(
            agent, "submit_result", "改善来自方法。没有地区分层。", task_id=task, claims=[bound]
        )["id"]
        agent.finish("done")
        owner = start(paths, lead)
        assert material not in native.prompt(owner, []) and quote not in native.prompt(owner, [])
        main = statement(msg, change="新设备改变结果。" if revision else "")
        main["basis"][0]["quote"] = "改善来自方法。"
        other = statement(msg, label="region", statement="分层待查。")
        other["basis"][0]["quote"] = "没有地区分层。"
        ref = submit(owner, "submit_report", "改善来自方法。分层待查。", claims=[main, other])["id"]
        owner.finish("done")
        return ref, msg

    post(team)
    report, prior = work(start(paths, lead), private, "method A")
    new = materials.upload(path, "方法.txt", b"method B")
    form.members[1].materials.append(new["id"])
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    assert rooms.detail(path, key)["posts"][-1]["affected_claims"] == ["gain"]
    preview = offer(team, report, 2)
    main, other = preview["report"]["science"]["claims"]
    assert main["changes"] == [{"via": prior, "reason": "其他成员引用的材料有更新"}]
    assert other["changes"] == []
    assert all(
        value not in encode(preview) for value in (new["id"], private, new["name"], new["sha256"])
    )
    rooms.send(path, key, continue_form(preview, report=True))
    work(start(paths, lead), new["id"], "method B", revision=True)
    saved = rooms.detail(path, key)["posts"][-1]["evidence"]["science"]
    assert not saved.get("pending")


def test_unselected_review_versions_are_not_new_supplements(paths, team):
    path, key, form, _, author, checker = team
    original = complete(paths, team)
    selected = form.members[2].materials[0]
    earlier = materials.upload(path, "记录.csv", b"export Q20")["id"]
    form.members[2].materials.append(earlier)
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    review = claim_review.Request(
        id=new_id(), revision=2, reviewer=checker, materials=[selected], statement="改善来自方法。"
    )
    claim_review.request(path, key, original, review)
    checking = start(paths, checker)
    assert checking.materials == [selected]
    assert invoke(checking, "read_material", id=selected)["text"] == "export Q47"
    evidence = statement(selected)
    evidence["basis"][0]["quote"] = "export Q47"
    reply = submit(
        checking,
        "submit_result",
        evidence["statement"],
        task_id=review.id,
        assessment="partial",
        claims=[evidence],
    )["id"]
    checking.finish("done")
    follow = continue_form(offer(team, original, 2, author, False), report=True, notes=[reply])
    rooms.send(path, key, follow)
    owner = start(paths, author)
    claim = statement(reply)
    claim["basis"][0]["quote"] = evidence["statement"]
    report = submit(owner, "submit_result", claim["statement"], task_id=follow.id, claims=[claim])["id"]
    owner.finish("done")
    before = offer(team, report, 2, author, False)
    assert before["report"]["science"]["claims"][0]["changes"] == []
    later = materials.upload(path, "记录.csv", b"export Q88")["id"]
    form.members[2].materials.append(later)
    rooms.save(path, EditRoom(revision=2, **form.model_dump()), key)
    after = offer(team, report, 3, author, False)
    assert after["report"]["science"]["claims"][0]["changes"] == [
        {"via": reply, "reason": "其他成员引用的材料有更新"}
    ]
    assert not any(key in encode(after) for key in (earlier, selected, later))


def test_study_identity_preserves_distinct_versions_and_discards_doi_prefix_matches(paths, team):
    path, key, form, _, author, _ = team
    job, task, mid = solo(paths, team)
    link = statement(mid)
    link["basis"][0].update(study="Trial ALPHA", doi="https://doi.org/10.1234/Alpha")
    ref = submit(job, "submit_result", link["statement"], task_id=task, claims=[link])["id"]
    job.finish("done")
    assert (
        rooms.detail(path, key)["posts"][-1]["evidence"]["science"]["claims"][0]["basis"][0]["doi"]
        == "10.1234/alpha"
    )
    updated = materials.upload(path, "paper.md", b"Supersedes DOI: 10.1234/alpha. See Table 1.")
    unrelated = materials.upload(path, "independent.md", b"DOI: 10.1234/alpha-2 and 10.1234/alpha.2")
    form.members[1].materials.extend([updated["id"], unrelated["id"]])
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    view = offer(team, ref, 2, author, False)
    changes = view["report"]["science"]["claims"][0]["changes"]
    assert changes == [{"id": updated["id"], "reason": "提及同一 DOI"}]


def test_amendment_can_retain_old_definitions_but_not_obsolete_data(paths, team):
    path, key, form, lead, *_ = team
    ids = [
        materials.upload(path, name, data)["id"]
        for name, data in (("series.csv", b"x\n1"), ("protocol.txt", b"unit seconds, batch A"))
    ]
    form.members[0].materials.extend(ids)
    rooms.save(path, EditRoom(revision=1, **form.model_dump()), key)
    post(team, revision=2)
    first = start(paths, lead)
    fact = {"label": "N", "source": ids[0], "column": "x", "rows": [1], "depends_on": [ids[1]]}
    ref = submit(first, "submit_report", "N={{N}}", facts=[fact])["id"]
    first.finish("done")
    fresh = materials.upload(path, "protocol.txt", b"add batch B")["id"]
    newer = materials.upload(path, "series.csv", b"x\n2")["id"]
    form.members[0].materials.extend([fresh, newer])
    rooms.save(path, EditRoom(revision=2, **form.model_dump()), key)
    rooms.send(path, key, continue_form(offer(team, ref, 3), report=True))
    second = start(paths, lead)
    changed = dict(fact, depends_on=[ids[1], fresh], version_note="按原版的秒为单位，补件增加批次 B。")
    assert "error" in submit(second, "submit_report", "N={{N}}", facts=[changed])
    changed.update(source=newer, depends_on=[*ids, fresh])
    assert "error" in submit(second, "submit_report", "N={{N}}", facts=[changed])
    changed.update(depends_on=[ids[1], fresh])
    assert "id" in submit(second, "submit_report", "N={{N}}", facts=[changed])
    second.finish("done")
    saved = rooms.detail(path, key)["posts"][-1]["evidence"]
    assert not saved["needs_recheck"] and saved["facts"][0]["version_note"] == changed["version_note"]
