"""Use only synthetic local editions and the same MCP entry point as both runtimes."""

import json

import pytest

from spur import antigravity, bridge, literature, materials, native, service
from spur.db import new_id, transaction
from spur.jobs import claim
from spur.models import Access, Chat, Member, Message

from .test_teams import invoke
from .test_work import start


def desk(paths, documents, tools=("search_literature",), runtime="codex", *, ready=True):
    db = paths.database
    person = service.save_member(
        db, Member(name="文献员", role="核对原件", runtime=runtime, model="model", tools=list(tools))
    )
    chat = service.create_chat(db, Chat(member_id=person["id"]))
    records = [materials.upload(db, name, content.encode()) for name, content in documents.items()]
    ids = [m["id"] for m in records]
    updated = service.set_access(db, chat["id"], Access(revision=1, materials=ids))
    service.send(
        db,
        chat["id"],
        Message(native_tools=False, id=new_id(), revision=updated["revision"], body="核对文献"),
    )
    job = start(paths, person["id"]) if ready else claim(paths)
    return job, ids, chat["id"]


@pytest.mark.parametrize("runtime", ["codex", "agy"])
def test_search_keeps_both_editions_separate_and_provider_schema(paths, runtime):
    csl = [
        {
            "title": "Synthetic clocks",
            "DOI": "https://doi.org/10.0000/Example",
            "author": [{"family": "Li", "given": "W"}],
            "abstract": "No overlap at dawn.",
            "issued": {"date-parts": [[2025, 6]]},
        }
    ]
    ris = "TY  - JOUR\nTI  - Another clock\nAU  - Lin\nAB  - Overlap\n  was substantial\nDO  - 10.0000/example\nER  - \n"
    job, ids, _ = desk(
        paths, {"a.json": json.dumps(csl), "b.ris": ris, "noise.tsv": "time\n12"}, runtime=runtime
    )
    assert "search_literature" in native.prompt(job, [])
    assert "search_literature(terms, match?, ids?, offset?)" in antigravity.tool_guide(job)
    result = invoke(job, "search_literature", terms=["CLOCK", "overlap"], match="all")
    assert result["total_hits"] == 2 and result["distinct_dois"] == 1
    assert result["bibliography_hits"] == {"total": 2, "with_abstract": 2, "without_doi": 0}
    assert all(
        h["matched_fields"] == {"title": ["CLOCK"], "abstract": ["overlap"]} for h in result["results"]
    )
    assert {h["abstract_excerpt"] for h in result["results"]} == {
        "No overlap at dawn.",
        "Overlap was substantial",
    }
    assert {a["id"] for a in result["results"]} == set(ids[:2])
    assert all(a["same_doi_hits"] == 2 and a["kind"] == "bibliography" for a in result["results"])
    assert sum(bool(i.get("skipped")) for i in result["scope"]) == 1
    first = invoke(job, "search_literature", terms=["overlap"], ids=[ids[0]])["results"][0]
    assert first["record"] == 1 and first["year"] == "2025" and first["author"] == "W Li"
    assert first["field"] == "abstract" and first["excerpt"].startswith("No overlap")
    second = invoke(job, "search_literature", terms=["substantial"])["results"][0]
    assert second["excerpt"] == "Overlap was substantial"
    job.finish("done")


def test_abstract_coverage_counts_all_matching_records_not_pages_or_independent_studies(paths):
    entries = [
        {"title": "Clock", "DOI": f"10.0000/test{i}", "abstract": "Clock estimates disagree."}
        for i in range(9)
    ]
    entries.append({"title": "Clock", "abstract": "  "})
    job, _, _ = desk(
        paths, {"all.json": json.dumps(entries), "note.md": "Clock", "source.bib": "@book{Clock}"}
    )
    result = invoke(job, "search_literature", terms=["clock"], offset=8)
    assert result["total_hits"] == 12 and result["distinct_dois"] == 9
    assert result["bibliography_hits"] == {"total": 10, "with_abstract": 9, "without_doi": 1}
    assert "相互独立" in result["limits"]
    first, second, *_ = result["results"]
    assert first["matched_fields"] == {"title": ["clock"], "abstract": ["clock"]}
    assert first["has_abstract"] and first["abstract_excerpt"] == "Clock estimates disagree."
    assert not second["has_abstract"] and "abstract_excerpt" not in second


def test_ris_may_wrap_a_field_immediately_after_an_empty_tag(paths):
    record = "TY  - JOUR\r\nTI  -\r\n  Clocks\r\nAB  - \r\n  Station observations\r\n  on site\r\nER  - "
    job, _, _ = desk(paths, {"notes.ris": record + "\r\n", "raw.bib": "@book{Clocks}\n@book{Station}"})
    result = invoke(job, "search_literature", terms=["Clocks", "Station"], match="all")
    assert result["bibliography_hits"] == {"total": 1, "with_abstract": 1, "without_doi": 1}
    first, raw = result["results"]
    assert first["title"] == "Clocks" and first["abstract_excerpt"] == "Station observations on site"
    assert record[first["record_start"] : first["record_end"]] == record
    assert raw["kind"] == "text" and "record" not in raw
    assert "BibTeX 按整份文件匹配" in result["limits"]


def test_bad_or_empty_exports_are_not_zero_result_searches(paths):
    job, ids, _ = desk(
        paths,
        {
            "missing.json": '[{"title":"clock"},{"name":"clock"}]',
            "unfinished.ris": "TY  - BOOK\nTI  - clock\nER  - \nTY  - JOUR\nTI  - more",
            "bad.json": '{"title":',
            "other.md": "unrelated",
        },
    )
    result = invoke(job, "search_literature", terms=["clock"])
    assert result["total_hits"] == 0
    assert {s["id"] for s in result["scope"] if s.get("skipped")} == set(ids[:3])
    assert next(s for s in result["scope"] if s["id"] == ids[3])["searched"] == 1
    with transaction(job.path, write=False) as db:
        assert not db.execute(
            "SELECT 1 FROM events WHERE turn_id=? AND kind='read'", (job.id,)
        ).fetchone()


@pytest.mark.parametrize("fmt", ["object", "array", "wrapper", "ris"])
def test_edition_contains_exact_record_boundaries_with_escapes_and_repeated_titles(paths, fmt):
    raw = r'{"title":"Count \"signals\"", "abstract":"matched \u793a\u4f8b"}'
    items = '[  {"title":"🧪", "items": [1,2]},\r\n  ' + raw + "   ]"
    name = "export.json"
    if fmt == "object":
        text = "   " + raw + "\n "
    elif fmt == "array":
        text = items
    elif fmt == "wrapper":
        text = '{"preview":{"items":' + items + '},"items" : ' + items + ', "name": "a"}'
    else:
        name = "export.ris"
        raw = "TY  - JOUR\r\nTI  - More\r\nAB  - matched\r\n  示例\r\nER  - "
        text = "TY  - JOUR\r\nTI  - 🧪\r\nER  - \r\n" + raw + "\r\n"
    job, _, _ = desk(paths, {name: text})
    result = invoke(job, "search_literature", terms=["示例"])
    (hit,) = result["results"]
    assert hit["record_start"] == text.rindex(raw)
    assert text[hit["record_start"] : hit["record_end"]] == raw


def test_original_offsets_and_pagination(paths):
    lines = "🧪" * 200 + "\n查对 [C++]\n"
    job, ids, _ = desk(paths, {"摘要.txt": lines, "导出.json": json.dumps([{"title": "C++"}] * 10)})
    first = invoke(job, "search_literature", terms=["c++"])
    assert first["total_hits"] == 11 and first["next_offset"] == 8
    rest = invoke(job, "search_literature", terms=["c++"], offset=8)
    assert rest["next_offset"] is None
    combined = first["results"] + rest["results"]
    assert [m["record"] for m in combined if m["id"] == ids[1]] == list(range(1, 11))
    match = combined[-1]
    read = invoke(job, "read_material", id=match["id"], offset=match["start"])
    assert match["line"] == 2 and read["text"] == match["excerpt"]
    assert not invoke(job, "search_literature", terms=[".*"])["results"]


def test_pdf_matching_is_per_page_and_only_uses_reported_page_numbers():
    source = {
        "name": "scan.pdf",
        "id": new_id(),
        "sha256": "a" * 64,
        "extracted": "〔第 1 页〕\nA\n\n〔第 3 页〕\nB clock",
    }
    assert not literature.search(literature.Search(terms=["A", "B"], match="all"), [source])["results"]
    hit = literature.search(literature.Search(terms=["clock"]), [source])["results"][0]
    assert hit["page"] == 3 and source["extracted"][hit["start"] :] == hit["excerpt"]


@pytest.mark.parametrize(
    "bad",
    [
        {"terms": [" "]},
        {"terms": "x"},
        {"terms": []},
        {"terms": ["x"], "offset": True},
        {"terms": ["hi"], "path": "outside"},
        {"terms": ["x" * 81]},
    ],
)
def test_invalid_queries_are_denied(paths, bad):
    job, _, _ = desk(paths, {"paper.txt": "hi"})
    assert "error" in invoke(job, "search_literature", **bad)


def test_research_tools_explain_how_to_correct_invalid_fields_without_echoing_input(paths):
    job, ids, _ = desk(paths, {"a.csv": "k,v\nx,0"}, ("inspect_tables", "search_literature"))
    long_query = invoke(job, "search_literature", terms=["sensitive"] * 7)
    assert "1 至 6" in long_query["error"] and "sensitive" not in str(long_query)
    blank = invoke(job, "inspect_tables", ids=ids, missing=["", "NA"])
    assert "空白" in blank["error"] and "missing" in blank["error"]
    unknown = invoke(job, "inspect_tables", ids=ids, private_field="private_value")
    assert "error" in unknown and "private" not in str(unknown)
    with transaction(paths.database, write=False) as db:
        assert not db.execute("SELECT * FROM research_runs").fetchall()
        assert not db.execute("SELECT id FROM events WHERE detail LIKE '%private%'").fetchall()
    assert invoke(job, "inspect_tables", ids=ids, missing=["NA"])["receipt"]


def test_search_does_not_leak_materials_outside_snapshot_or_effective_grants(paths):
    job, ids, chat = desk(paths, {"paper.txt": "open"})
    other = materials.upload(job.path, "private.txt", b"private")
    service.set_access(job.path, chat, Access(revision=2, materials=[*ids, other["id"]]))
    assert "private" not in str(invoke(job, "search_literature", terms=["open"]))
    denied = invoke(job, "search_literature", terms=["open"], ids=[other["id"]])
    assert "error" in denied and other["id"] not in str(denied)
    with transaction(job.path) as db:
        db.execute("DELETE FROM grants WHERE material_id=?", (ids[0],))
    assert "error" in invoke(job, "search_literature", terms=["open"])


def test_tool_requires_explicit_access_and_real_send(paths):
    job, _, _ = desk(paths, {"paper.txt": "open"}, tools=())
    names = [v["name"] for v in bridge.handle(job.path, job.ticket, "tools/list", {})["tools"]]
    assert "search_literature" not in names
    assert "error" in invoke(job, "search_literature", terms=["x"])


def test_tool_waits_for_delivery_and_verifies_original(paths):
    job, ids, _ = desk(paths, {"paper.txt": "open"}, ready=False)
    assert "error" in invoke(job, "search_literature", terms=["x"])
    job.connected(new_id(), "test", "model", "start")
    job.sending()
    with transaction(job.path) as db:
        db.execute("UPDATE materials SET data=X'30' WHERE id=?", (ids[0],))
    assert "校验" in invoke(job, "search_literature", terms=["x"])["error"]
