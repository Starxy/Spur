"""A07, A10 · Visibility, membership and purpose grants are independent."""

import pytest
from .support import BASE, R17, assert_failure, assert_one_task, submit, upload, upload_inputs



def act_as(client, tokens, principal):
    if principal is None:
        client.headers.pop("Authorization", None)
    else:
        client.headers["Authorization"] = f"Bearer {tokens[principal]}"


@pytest.mark.parametrize(
    "principal,status,code",
    [
        (None, 401, "unauthenticated"),
        ("disabled", 401, "unauthenticated"),
        ("removed", 404, "not_found"),
        ("outsider", 404, "not_found"),
        ("second", 404, "not_found"),
        ("reader", 403, "forbidden"),
        ("metadata", 403, "forbidden"),
    ],
)
def test_a07_identity_membership_and_action(client, db, tokens, principal, status, code):
    inputs = upload_inputs(client)
    act_as(client, tokens, principal)
    response = submit(client, inputs)
    error = assert_failure(response, status, code)
    assert_failure(upload(client, key="another"), status, code)
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"
    assert all(value not in error["message"] for value in inputs.values())
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM request_receipt").scalar() == 3
        assert conn.exec_driver_sql("SELECT count(*) FROM task").scalar() == 0


def test_a07_duplicate_identity_and_bad_auth_scheme(client, token):
    for headers in [
        [("Authorization", f"Bearer {token}"), ("authorization", f"Bearer {token}")],
        {"Authorization": f"Basic {token}"},
        {"Authorization": "Bearer invalid"},
    ]:
        response = client.get(BASE + "/tasks/unknown", headers=headers)
        assert_failure(response, 401, "unauthenticated")
        assert response.headers["www-authenticate"] == "Bearer"


def grant_others(db):
    with db.begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO artifact_grant (project_id, rev, principal_id, can_view, can_read, can_analyze)
            SELECT a.project_id, a.rev, m.principal_id, true, m.principal_id <> 'metadata', false
            FROM artifact_revision a JOIN project_member m USING (project_id)
            WHERE a.project_id='R17' AND m.principal_id IN ('metadata','reader','peer')
        """)


def test_a07_reading_history_and_starting_work_are_separate(client, db, tokens):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    grant_others(db)
    url = f"{BASE}/artifacts/{inputs['log']}/content"
    act_as(client, tokens, "metadata")
    assert_failure(client.get(url), 403, "forbidden")
    assert_failure(client.get(receipt["statusUrl"]), 403, "forbidden")
    act_as(client, tokens, "reader")
    assert client.get(url).content == (R17 / "inputs/L1.txt").read_bytes()
    assert client.get(receipt["statusUrl"]).json()["inputs"] == inputs
    assert_failure(submit(client, inputs), 403, "forbidden")
    act_as(client, tokens, "peer")
    assert_failure(client.get(receipt["statusUrl"]), 404, "not_found")
    assert_failure(submit(client, inputs), 403, "forbidden")
    assert_one_task(db, receipt["taskId"])


def test_a07_cluster_of_inputs_hides_unknown_or_cross_project_before_use(client, db, tokens):
    inputs = upload_inputs(client)
    grant_others(db)
    act_as(client, tokens, "second")
    hidden = client.post(
        "/api/v1/projects/R18/artifacts",
        headers={"Idempotency-Key": "hidden"},
        data={"kind": "log", "source": "R18-private"},
        files={"file": ("L1.txt", b"private")},
    ).json()["rev"]
    act_as(client, tokens, "peer")
    errors = []
    for rev in (hidden, "unknown"):
        response = submit(client, inputs | {"log": rev})
        errors.append(assert_failure(response, 404, "not_found")["message"])
        assert_failure(client.get(f"{BASE}/artifacts/{rev}/content"), 404, "not_found")
    assert errors[0] == errors[1]
    assert "R18" not in errors[0]
    with db.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM outbox_event").scalar() == 0


def test_a07_equal_revision_ids_never_cross_project_boundaries(client, db, tokens):
    inputs = upload_inputs(client)
    rev = inputs["log"]
    # Deliberately give a different R18 original the same local revision.
    act_as(client, tokens, "second")
    target = "/api/v1/projects/R18/artifacts"
    receipt = client.post(
        target, headers={"Idempotency-Key": "different"},
        data={"kind": "log", "source": "r18-only"}, files={"file": ("L.txt", b"R18-only")},
    )
    assert receipt.status_code == 201
    with db.begin() as conn:
        conn.exec_driver_sql(
            """INSERT INTO artifact_revision
               SELECT project_id, %s, kind, source, size_bytes, sha256, payload, registered_by,
                      created_at FROM artifact_revision WHERE project_id='R18' AND rev=%s""",
            (rev, receipt.json()["rev"]),
        )
        conn.exec_driver_sql(
            "INSERT INTO artifact_grant VALUES ('R18',%s,'second',true,true,true,1)", (rev,)
        )
    inside = f"{BASE}/artifacts/{rev}/content"
    other = f"{target}/{rev}/content"
    assert client.get(other).content == b"R18-only"
    assert_failure(client.get(inside), 404, "not_found")
    act_as(client, tokens, "student")
    assert client.get(inside).content == (R17 / "inputs/L1.txt").read_bytes()
    assert_failure(client.get(other), 404, "not_found")


def test_a10_replays_recheck_both_requested_and_original_permissions(client, db):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    original = inputs["predictions"]
    url = f"{BASE}/artifacts/{original}/content"
    second = upload(
        client, "upload-p2", "P2.csv", (R17 / "inputs/P2.csv").read_bytes(),
        source="fixture-P2", kind="predictions",
    ).json()["rev"]
    alternative = inputs | {"predictions": second}
    with db.begin() as conn:
        conn.exec_driver_sql("UPDATE project SET policy_revision=2 WHERE id='R17'")
        conn.exec_driver_sql(
            "UPDATE artifact_grant SET can_analyze=false, revision=2 WHERE rev=%s", (original,)
        )
    assert_failure(submit(client, inputs), 403, "forbidden")
    # A valid new set must not reveal the outcome of the old key.
    assert_failure(submit(client, alternative), 403, "forbidden")
    assert client.get(url).status_code == 200
    assert client.get(receipt["statusUrl"]).status_code == 200

    with db.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE artifact_grant SET can_read=false, revision=3 WHERE rev=%s", (original,)
        )
    assert_failure(client.get(url), 403, "forbidden")
    assert_failure(client.get(receipt["statusUrl"]), 403, "forbidden")
    with db.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE artifact_grant SET can_view=false, revision=4 WHERE rev=%s", (original,)
        )
    for response in (
        client.get(url), client.get(receipt["statusUrl"]),
        submit(client, inputs), submit(client, alternative),
        upload(client, "upload-p1", "P1.csv", (R17 / "inputs/P1.csv").read_bytes(),
               source="fixture-P1", kind="predictions"),
        upload(client, key="upload-p1", data=b"changed"),
    ):
        error = assert_failure(response, 404, "not_found")
        assert all(value not in error["message"] for value in (original, receipt["taskId"], "P1"))
    with db.connect() as conn:
        snapshot = conn.exec_driver_sql(
            "SELECT grant_revision, grant_snapshot FROM task_input WHERE rev=%s", (original,)
        ).one()
        assert snapshot.grant_revision == 1
        assert snapshot.grant_snapshot == {
            "principalId": "student", "policyRevision": 1, "memberRevision": 1,
            "grantRevision": 1, "canView": True, "canRead": True, "canAnalyze": True,
        }
    assert_one_task(db, receipt["taskId"])


def test_a10_membership_revoked_between_requests_and_project_disabled(client, db):
    inputs = upload_inputs(client)
    receipt = submit(client, inputs).json()
    for revoked in (
        "UPDATE project_member SET enabled=false WHERE principal_id='student'",
        "UPDATE project SET enabled=false WHERE id='R17'",
    ):
        with db.begin() as conn:
            conn.exec_driver_sql("UPDATE project_member SET enabled=true WHERE principal_id='student'")
            conn.exec_driver_sql(revoked)
        assert_failure(client.get(receipt["statusUrl"]), 404, "not_found")
        assert_failure(submit(client, inputs), 404, "not_found")
        assert_failure(upload(client), 404, "not_found")
    assert_one_task(db, receipt["taskId"])
