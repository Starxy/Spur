"""A08–A09 · Check the wire representation before decoding collapses fields."""

import asyncio
import json

import httpx
import pytest
from .support import BASE, assert_failure, example, submit, upload, upload_inputs


ANALYSES = BASE + "/analyses"
ARTIFACTS = BASE + "/artifacts"


def counts(db):
    with db.connect() as conn:
        return tuple(
            conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar()
            for table in (
                "artifact_revision", "artifact_grant", "request_receipt",
                "task", "task_input", "outbox_event",
            )
        )


def test_a08_json_is_strict_and_original_text_is_preserved(client, db):
    inputs = upload_inputs(client)
    original = example("create") | {"inputs": inputs}
    baseline = counts(db)
    for invalid in (
        example("bad-inputs"),
        original | {"inputs": inputs | {"extra": "z"}},
        original | {"inputs": inputs | {"expected": inputs["log"]}},
        original | {"inputs": inputs | {"log": "A" * 65}},
        original | {"inputs": inputs | {"log": 0}},
        original | {"inputs": inputs | {"log": "L1\n"}},
        original | {"state": "Ready"},
        original | {"principal": "peer"},
        original | {"ruleRevision": "custom"},
        original | {"executor": "model"},
        original | {"kind": "anything"},
        original | {"question": True},
        original | {"question": "\0"},
        original | {"question": " \t\n\u3000"},
        original | {"question": "字" * 2001},
    ):
        response = client.post(ANALYSES, headers={"Idempotency-Key": "bad"}, json=invalid)
        assert_failure(response, 422, "invalid_request")
    encoded = json.dumps(original).encode()
    for malformed in (
        b"",
        b"[",
        b"null",
        b"\xff",
        encoded.decode().encode("utf-16"),
        b"[" * 2000 + b"]" * 2000,
        b'{"question":"fake",' + encoded[1:],
        encoded.replace(b'"log":', b'"log":"hidden","lo\\u0067":'),
        json.dumps(original | {"question": "\ud800"}).encode(),
    ):
        response = client.post(
            ANALYSES,
            headers={"Idempotency-Key": "bad", "Content-Type": "application/json"},
            content=malformed,
        )
        assert_failure(response, 422, "invalid_request")
    assert counts(db) == baseline
    question = " " + "🧪" * 1998 + "\n"
    result = submit(client, inputs, question=question)
    assert result.status_code == 202
    assert client.get(result.json()["statusUrl"]).json()["question"] == question


def test_a08_media_keys_and_path_ids(client, db):
    inputs = upload_inputs(client)
    baseline = counts(db)
    body = example("create") | {"inputs": inputs}
    for headers in (
        {}, {"Idempotency-Key": ""}, {"Idempotency-Key": "a" * 129},
        {"Idempotency-Key": "_hidden"}, {"Idempotency-Key": "a,b"},
        [("Idempotency-Key", "a"), ("iDEMpoteNcy-KEY", "b")],
    ):
        assert_failure(client.post(ANALYSES, headers=headers, json=body), 422, "invalid_request")
        response = client.post(
            ARTIFACTS, headers=headers, data={"kind": "log", "source": "test"},
            files={"file": ("L1.txt", b"hi")},
        )
        assert_failure(response, 422, "invalid_request")
    for path in (
        BASE + "/tasks/-hidden", BASE + "/tasks/" + "a" * 65,
        BASE + "/artifacts/E%20X/content", BASE + "/tasks/%E5%AD%97",
        "/api/v1/projects/_bad/tasks/T1", "/api/v1/projects/" + "A" * 65 + "/tasks/ok",
    ):
        assert_failure(client.get(path), 422, "invalid_request")
    for path, media in (
        (ARTIFACTS, "application/x-www-form-urlencoded"),
        (ARTIFACTS, "application/json"),
        (ANALYSES, "text/plain"),
        (ANALYSES, "multipart/form-data"),
    ):
        response = client.post(
            path, headers={"Content-Type": media, "Idempotency-Key": "bad"}, content=b"ignored"
        )
        assert_failure(response, 415, "unsupported_media")
    response = client.post(
        ANALYSES,
        headers={"Content-Encoding": "gzip", "Idempotency-Key": "bad"},
        json=body,
    )
    assert_failure(response, 415, "unsupported_media")
    assert counts(db) == baseline
    assert submit(client, inputs, key="a" * 128).status_code == 202


def test_a08_form_rejects_duplicates_unknown_fields_and_encoding_errors(client, db):
    kind = ("kind", (None, "log"))
    source = ("source", (None, "label"))
    file = ("file", ("L.txt", b"log"))
    for parts in (
        [kind, source], [kind, file], [source, file],
        [kind, source, file, kind], [kind, source, file, source], [kind, source, file, file],
        [kind, source, file, ("principal", (None, "forged"))],
        [kind, source, ("file", (None, "plain form field"))],
        [kind, ("source", ("source.txt", b"label")), file],
        [("kind", (None, "other")), source, file],
        [kind, ("source", (None, b"\xff")), file],
        [kind, ("source", (None, " \t　")), file],
        [kind, ("source", (None, "abc\0def")), file],
        [kind, ("source", (None, "字" * 121)), file],
        [kind, source, ("file", ("x", b"csv\0"))],
        [kind, source, ("file", ("x", b"\xff"))],
    ):
        response = client.post(ARTIFACTS, headers={"Idempotency-Key": "bad"}, files=parts)
        assert_failure(response, 422, "invalid_request")
    for media, body in (
        ("multipart/form-data", b"invalid"),
        ("multipart/form-data; boundary=a", b"--a\r\nbad"),
    ):
        response = client.post(
            ARTIFACTS, headers={"Content-Type": media, "Idempotency-Key": "bad"}, content=body
        )
        assert_failure(response, 422, "invalid_request")
    assert counts(db) == (0, 0, 0, 0, 0, 0)
    source_label = " " + "🧪" * 118 + "\t"
    accepted = upload(client, source=source_label)
    assert accepted.status_code == 201 and accepted.json()["source"] == source_label


def test_a08_auth_and_project_checks_precede_validation_errors(client, tokens):
    for user, status, code in [
        ("disabled", 401, "unauthenticated"),
        ("removed", 404, "not_found"),
        ("metadata", 403, "forbidden"),
    ]:
        for path in (ARTIFACTS, ANALYSES):
            response = client.post(
                path, headers={"Authorization": f"Bearer {tokens[user]}"}, content=b"invalid"
            )
            assert_failure(response, status, code)


def test_a09_file_limits_raw_bytes_and_untrusted_filename(client, db, tmp_path):
    limit = 1024 * 1024
    payload = b"\xef\xbb\xbf" + b"t" * (limit - 5) + b"\r\n"
    target = tmp_path / "ignore.txt"
    result = upload(client, name=str(target), data=payload, source=str(target.name))
    assert result.status_code == 201
    assert result.json()["sizeBytes"] == limit
    rev = result.json()["rev"]
    original = client.get(f"{BASE}/artifacts/{rev}/content")
    assert original.status_code == 200
    assert original.content == payload
    assert not target.exists()

    after_success = counts(db)
    assert_failure(upload(client, data=payload + b"!"), 413, "too_large")
    assert_failure(upload(client, data=b""), 422, "invalid_request")
    assert counts(db) == after_success
    client.headers.pop("Authorization")
    assert_failure(upload(client, data=payload + b"!"), 413, "too_large")


@pytest.mark.parametrize("streamed", [False, True], ids=["declared", "chunked"])
def test_a09_body_limits_even_without_content_length(client, db, streamed):
    inputs = upload_inputs(client)

    def send(path, data, media):
        body = (data[i:i + 4096] for i in range(0, len(data), 4096)) if streamed else data
        response = client.post(
            path, headers={"Idempotency-Key": "limit", "Content-Type": media}, content=body
        )
        assert ("content-length" not in response.request.headers) == streamed
        return response

    data = json.dumps(example("create") | {"inputs": inputs}).encode().ljust(32 * 1024, b" ")
    assert send(ANALYSES, data, "application/json").status_code == 202
    baseline = counts(db)
    client.headers.pop("Authorization")
    assert_failure(send(ANALYSES, data + b" ", "application/json"), 413, "too_large")
    limit = 2 * 1024 * 1024
    media = "multipart/form-data; boundary=boundary"
    assert_failure(send(ARTIFACTS, b"x" * limit, media), 401, "unauthenticated")
    assert_failure(send(ARTIFACTS, b"x" * (limit + 1), media), 413, "too_large")
    assert counts(db) == baseline


def test_a09_chunked_multipart_never_skips_the_inner_limit(client, db):
    def streamed(size):
        yield b'--abc\r\nContent-Disposition: form-data; name="kind"\r\n\r\nlog\r\n'
        yield b'--abc\r\nContent-Disposition: form-data; name="source"\r\n\r\nlabel\r\n'
        yield b'--abc\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n'
        for i in range(0, size, 4096):
            yield b"t" * min(4096, size - i)
        yield b"\r\n--abc--\r\n"

    headers = {"Idempotency-Key": "inner", "Content-Type": "multipart/form-data; boundary=abc"}
    limit = 1024 * 1024
    accepted = client.post(ARTIFACTS, headers=headers, content=streamed(limit))
    assert accepted.status_code == 201
    assert accepted.json()["sizeBytes"] == limit
    rejected = client.post(ARTIFACTS, headers=headers, content=streamed(limit + 1))
    assert_failure(rejected, 413, "too_large")
    assert counts(db) == (1, 1, 1, 0, 0, 0)


def test_a09_limit_simultaneous_body_buffers_before_database_access(application, server, db):
    async def exercise():
        received = []
        release = asyncio.Event()

        async def body(index):
            received.append(index)
            await release.wait()
            yield b"{}"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://127.0.0.1"
        ) as sender:
            requests = [
                asyncio.create_task(sender.post(ANALYSES, content=body(i))) for i in range(10)
            ]
            await asyncio.sleep(0)
            buffered = len(received)
            release.set()
            responses = await asyncio.wait_for(asyncio.gather(*requests), 10)
            assert 0 < buffered < len(requests)
            assert len(received) == len(requests)
            for response in responses:
                assert_failure(response, 401, "unauthenticated")

    asyncio.run(exercise())
    assert counts(db) == (0, 0, 0, 0, 0, 0)
