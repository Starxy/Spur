import json
from contextlib import contextmanager

import httpx2
import pytest

from spur import discovery, literature
from tests.test_api import make_client

FIELD = "calibration & risk"


def test_lookup_has_no_room_context_and_only_user_import_creates_a_material(paths, monkeypatch):
    calls = []

    def read(url, params):
        calls.append((url, params))
        item = {
            "source": "MED",
            "id": "104",
            "title": "A   sample\narticle",
            "pubYear": "2024",
            "doi": "https://doi.org/10.1234/TRIAL",
            "authorString": "Test A",
            "pubType": "preprint",
            "abstractText": "not requested",
        }
        return {
            "hitCount": 54,
            "resultList": {
                "result": [
                    item,
                    dict(item, id="105", doi="10.1234/trial"),
                    {"source": "PPR", "id": "207", "title": "Other"},
                    {"title": "No key"},
                ]
            },
        }

    monkeypatch.setattr(discovery, "fetch", read)
    with make_client(paths) as client:
        form = {"source": "Europe PMC", "query": FIELD}
        for extra in (
            {"url": "https://example.org"},
            {"source": "custom"},
            {"room_id": "0" * 32},
            {"query": "ab\x00cd"},
            {"query": "  "},
            {"query": "x" * 401},
        ):
            assert client.post("/api/discovery", json={**form, **extra}).status_code == 422
        assert not calls
        result = client.post("/api/discovery", json=form).json()
        assert calls == [
            (discovery.PMC, dict(query=FIELD, resultType="lite", format="json", pageSize=15))
        ]
        assert result["search"]["total"] == 54 and result["search"]["returned"] == 4
        assert result["search"]["retrieved_at"] and result["search"]["query"] == FIELD
        assert [i["source_rank"] for i in result["items"]] == [1, 3]
        assert "DOI" not in result["items"][1]
        assert result["items"][0]["source_type"] == "preprint"
        assert not client.get("/api/state").json()["materials"]
        encoded = json.dumps(result)
        assert "not requested" not in encoded
        saved = client.post(
            "/api/materials", headers={"X-Spur-Filename": "example.json"}, content=encoded
        )
        assert saved.status_code == 200
        data = client.get("/api/materials/" + saved.json()["id"] + "/file").text
        first, second = list(literature.csl_records(data))
        assert first[2]["year"] == "2024" and first[2]["title"] == "A sample article"
        assert first[2]["doi"] == "10.1234/trial" and first[2]["author"] == "Test A"
        assert json.loads(data[second[0] : second[1]])["id"] == "PPR:207"


def test_crossref_and_empty_result(monkeypatch):
    items = [
        {
            "DOI": "10.1234/a",
            "title": ["Test"],
            "author": [{"given": "Jane", "family": "Doe", "affiliation": "Omit"}, {"name": "Group"}],
            "issued": {"date-parts": [[2025, 4]]},
            "container-title": ["J. Test"],
            "type": "article",
        }
    ]

    def read(url, params):
        assert url == discovery.CROSSREF and params["query.bibliographic"] == FIELD
        return {"message": {"total-results": len(items), "items": items}}

    monkeypatch.setattr(discovery, "fetch", read)
    form = discovery.Lookup(source="Crossref", query=FIELD)
    [entry] = discovery.preview(form)["items"]
    assert entry["author"] == [{"literal": "Jane Doe, Group"}]
    assert entry["container-title"] == "J. Test" and entry["issued"]["date-parts"] == [[2025]]
    items.clear()
    assert discovery.preview(form)["items"] == []


@pytest.mark.parametrize(
    "code,body,expected",
    [
        (429, b"", 429),
        (400, b"", 422),
        (302, b"", 502),
        (200, b"bad", 502),
        (200, b"{}", 502),
        (200, b"x" * 100, 502),
    ],
)
def test_no_redirects_oversize_or_invalid_data(paths, monkeypatch, code, body, expected):
    @contextmanager
    def stream(method, url, **kwargs):
        assert url == discovery.PMC and method == "GET" and kwargs["follow_redirects"] is False
        yield httpx2.Response(code, content=body, request=httpx2.Request(method, url))

    monkeypatch.setattr(discovery, "MAX_BYTES", 64)
    monkeypatch.setattr(discovery.httpx2, "stream", stream)
    with make_client(paths) as client:
        response = client.post("/api/discovery", json={"source": "Europe PMC", "query": FIELD})
        assert response.status_code == expected
        assert FIELD not in response.text
        assert not client.get("/api/state").json()["materials"]
