"""Only the researcher selects versions. Remote requests never contain a room or a prompt."""

import json
from contextlib import contextmanager

import pytest

from spur import literature, science, wire, zotero
from spur.db import Problem, transaction
from tests.test_api import make_client

PAPER = {"key": "A2345678", "version": 2}
ATTACHMENT = {"key": "PDF23456", "version": 7}
CHOICE = {"library": "users/14", "paper": PAPER}
SELECTION = {**CHOICE, "attachment": ATTACHMENT, "parts": ["citation", "fulltext", "annotations"]}


@pytest.fixture
def remote(monkeypatch):
    monkeypatch.setenv("ZOTERO_API_KEY", "test-secret")
    monkeypatch.delenv("ZOTERO_LIBRARY_ID", raising=False)
    monkeypatch.delenv("ZOTERO_LIBRARY_TYPE", raising=False)
    attachment = {
        **ATTACHMENT,
        "data": {
            "parentItem": PAPER["key"],
            "title": "PDF",
            "itemType": "attachment",
            "contentType": "application/pdf",
        },
    }
    entries = {
        "keys/current": {"userID": 14, "key": "test-secret"},
        "users/14/items/top": [{**PAPER, "data": {"title": "A study", "itemType": "journalArticle"}}],
        "users/14/items/A2345678": {
            **PAPER,
            "data": {
                "title": "A study: year / results",
                "itemType": "journalArticle",
                "DOI": "10.1111/research",
                "extra": "private",
                "tags": ["not requested"],
            },
        },
        "users/14/items/A2345678/children": [attachment],
        "users/14/items/PDF23456": attachment,
        "users/14/items/PDF23456/fulltext": {
            "content": "source text",
            "indexedPages": 3,
            "totalPages": 5,
        },
        "users/14/items/PDF23456/children": [
            {
                "key": "ANN23456",
                "version": 1,
                "data": {
                    "itemType": "annotation",
                    "parentItem": ATTACHMENT["key"],
                    "annotationPageLabel": "xi",
                    "annotationText": "a quote",
                    "annotationComment": "annotation only",
                    "tags": ["private"],
                },
            }
        ],
    }
    calls = []

    @contextmanager
    def stream(method, url, **options):
        assert method == "GET" and url.startswith("https://api.zotero.org/")
        assert options["follow_redirects"] is False and "test-secret" not in url
        assert options["headers"]["Zotero-API-Key"] == "test-secret"
        route = url.removeprefix("https://api.zotero.org/")
        calls.append((route, options["params"]))
        value = entries[route]

        class Response:
            status_code = value if isinstance(value, int) else 200
            headers = {"Last-Modified-Version": "9", "Total-Results": "1"}

            def iter_bytes(self, size):
                yield json.dumps(value).encode()

        yield Response()

    monkeypatch.setattr(zotero.httpx2, "stream", stream)
    return entries, calls


def test_read_only_preview_and_separate_versioned_imports(paths, remote):
    entries, calls = remote
    assert "ZOTERO_API_KEY" not in wire.environment()
    with make_client(paths) as client:
        assert (
            client.post("/api/zotero/search", json={"query": "A", "url": "http://other"}).status_code
            == 422
        )
        assert not calls
        hits = client.post("/api/zotero/search", json={"query": "A"}).json()
        assert hits["library"] == "users/14" and hits["items"][0]["version"] == 2
        assert "test-secret" not in str(hits)
        assert client.post("/api/zotero/attachments", json=CHOICE).json()[0]["version"] == 7
        preview = client.post("/api/zotero/preview", json=SELECTION).json()
        assert "3/5" in preview[1]["summary"] and "仅部分" in preview[1]["summary"]
        assert (
            "annotation only" not in preview[1]["excerpt"] and "source text" not in preview[2]["excerpt"]
        )
        assert "页 xi" in preview[2]["excerpt"] and "private" not in str(preview)
        assert client.get("/api/state").json()["materials"] == []
        form = {**SELECTION, "checksums": {p["part"]: p["sha256"] for p in preview}}
        saved = client.post("/api/zotero/import", json=form).json()
        assert len(saved) == 3 and saved == client.post("/api/zotero/import", json=form).json()
        assert all(p["sha256"] == s["sha256"] for p, s in zip(preview, saved, strict=True))
        entries["users/14/items/PDF23456/fulltext"]["content"] = "edited"
        assert client.post("/api/zotero/import", json=form).status_code == 409
        entries["users/14/items/PDF23456"]["version"] += 1
        assert client.post("/api/zotero/preview", json=SELECTION).status_code == 409
        with transaction(paths.database, write=False) as db:
            assert db.execute("SELECT count(*) FROM materials").fetchone()[0] == 3
            assert not db.execute("SELECT 1 FROM grants").fetchone()
            assert not db.execute("SELECT 1 FROM turns").fetchone()
    claim = {
        "basis": [{"source": {**saved[0], "kind": "material"}, "study": "A study"}],
        "depends_on": [],
    }
    assert science.impact(claim, [dict(saved[2], header="")]) == [
        {"id": saved[2]["id"], "reason": "同一 Zotero 条目有新附件或批注"}
    ]


def test_citation_never_fetches_annotation_or_fulltext_and_checks_parent(remote):
    entries, calls = remote
    result = zotero.preview(zotero.Selection(**CHOICE, parts=["citation"]))
    assert len(result) == 1 and "private" not in str(result)
    assert all("PDF" not in route and "children" not in route for route, _ in calls)
    entries["users/14/items/PDF23456"]["data"]["parentItem"] = "XXX23456"
    with pytest.raises(Problem, match="不属于"):
        zotero.preview(zotero.Selection(**SELECTION))
    assert all("children" not in route and "fulltext" not in route for route, _ in calls)


def test_csl_search_reads_publication_year_and_all_authors_without_library_metadata(remote):
    entries, _ = remote
    entry = entries["users/14/items/A2345678"]
    data = entry["data"]
    data.update(
        dateModified="2026-11-11T13:01:00Z",
        creators=[
            {"creatorType": "author", "firstName": "A", "lastName": "B"},
            {"creatorType": "author", "name": "Health Group"},
            {"creatorType": "editor", "lastName": "Guest"},
        ],
    )
    info = zotero.summary(entry)
    assert not info["date"] and "issued" not in zotero.citation(entry, info)
    for day in ("2023年1月", "June 2023", "2023-01-15"):
        data["date"] = day
        record = zotero.collect(zotero.Selection(**CHOICE, parts=["citation"]))[0]["data"].decode()
        _, _, fields = next(literature.csl_records(record))
        assert fields["author"] == "A B, Health Group" and fields["year"] == "2023"
        assert "2026" not in record and "private" not in record


def test_missing_content_wrong_library_and_credential_errors_fail_closed(monkeypatch, remote):
    entries, calls = remote
    entries["users/14/items/PDF23456/fulltext"] = 404
    with pytest.raises(Problem, match="同步全文"):
        zotero.preview(zotero.Selection(**SELECTION))
    entries["users/14/items/PDF23456/fulltext"] = 302
    with pytest.raises(Problem, match="没有返回"):
        zotero.preview(zotero.Selection(**SELECTION))
    monkeypatch.setenv("ZOTERO_LIBRARY_TYPE", "group")
    with pytest.raises(Problem, match="群组库"):
        zotero.search(zotero.Search(query="x"))
    monkeypatch.setenv("ZOTERO_LIBRARY_ID", "77")
    with pytest.raises(Problem, match="变化"):
        zotero.attachments(zotero.Paper(**CHOICE))
    monkeypatch.delenv("ZOTERO_API_KEY")
    with pytest.raises(Problem, match="ZOTERO_API_KEY"):
        zotero.search(zotero.Search(query="x"))
    assert not any(route.startswith("groups/") for route, _ in calls)
