"""M1-01: project-scoped inputs, immutable receipts and a transactional outbox."""

from alembic import op

revision = "0001_intake"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE project (
            id varchar(64) PRIMARY KEY,
            name text NOT NULL,
            synthetic boolean NOT NULL DEFAULT false,
            enabled boolean NOT NULL DEFAULT true,
            policy_revision bigint NOT NULL DEFAULT 1 CHECK (policy_revision > 0)
        )
    """)
    op.execute("""
        CREATE TABLE project_member (
            project_id varchar(64) REFERENCES project (id),
            principal_id varchar(64),
            enabled boolean NOT NULL DEFAULT true,
            can_register boolean NOT NULL DEFAULT false,
            can_analyze boolean NOT NULL DEFAULT false,
            can_view_tasks boolean NOT NULL DEFAULT false,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            PRIMARY KEY (project_id, principal_id)
        )
    """)
    op.execute("""
        CREATE TABLE artifact_revision (
            project_id varchar(64),
            rev varchar(64),
            kind text NOT NULL CHECK (kind IN ('expected','predictions','log')),
            source varchar(120) NOT NULL CHECK (btrim(source) <> ''),
            size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 1048576),
            sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
            payload bytea NOT NULL CHECK (octet_length(payload) = size_bytes),
            registered_by varchar(64) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, rev),
            UNIQUE (project_id, rev, kind),
            FOREIGN KEY (project_id, registered_by) REFERENCES project_member
        )
    """)
    op.execute("""
        CREATE TABLE artifact_grant (
            project_id varchar(64),
            rev varchar(64),
            principal_id varchar(64),
            can_view boolean NOT NULL,
            can_read boolean NOT NULL,
            can_analyze boolean NOT NULL,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            PRIMARY KEY (project_id, rev, principal_id),
            FOREIGN KEY (project_id, rev) REFERENCES artifact_revision,
            FOREIGN KEY (project_id, principal_id) REFERENCES project_member
        )
    """)
    op.execute("""
        CREATE TABLE task (
            project_id varchar(64),
            id varchar(64),
            kind text NOT NULL CHECK (kind = 'coverage_diagnosis'),
            question varchar(2000) NOT NULL CHECK (btrim(question) <> ''),
            rule_revision text NOT NULL CHECK (rule_revision = 'coverage/v1'),
            requested_by varchar(64) NOT NULL,
            basis text NOT NULL CHECK (basis = 'direct'),
            state text NOT NULL CHECK (state = 'Ready'),
            revision bigint NOT NULL CHECK (revision = 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, id),
            FOREIGN KEY (project_id, requested_by) REFERENCES project_member
        )
    """)
    op.execute("""
        CREATE TABLE task_input (
            project_id varchar(64),
            task_id varchar(64),
            slot text,
            rev varchar(64) NOT NULL,
            grant_revision bigint NOT NULL CHECK (grant_revision > 0),
            grant_snapshot jsonb NOT NULL CHECK (jsonb_typeof(grant_snapshot) = 'object'),
            PRIMARY KEY (project_id, task_id, slot),
            FOREIGN KEY (project_id, task_id) REFERENCES task,
            FOREIGN KEY (project_id, rev, slot)
                REFERENCES artifact_revision (project_id, rev, kind)
        )
    """)
    # A composite key and the typed FK allow at most three slots. Check the
    # lower bound at commit, once the task and all its inputs have been added.
    op.execute("""
        CREATE FUNCTION require_task_inputs() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            project_ref text;
            task_ref text;
        BEGIN
            IF TG_TABLE_NAME = 'task' THEN
                project_ref := NEW.project_id;
                task_ref := NEW.id;
            ELSE
                project_ref := OLD.project_id;
                task_ref := OLD.task_id;
            END IF;
            IF EXISTS (SELECT FROM task WHERE project_id = project_ref AND id = task_ref)
                AND (SELECT count(*) FROM task_input
                     WHERE project_id = project_ref AND task_id = task_ref) <> 3 THEN
                RAISE EXCEPTION 'Incomplete task inputs' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER new_task_inputs AFTER INSERT OR UPDATE ON task
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_task_inputs()
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER keep_task_inputs AFTER DELETE OR UPDATE ON task_input
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_task_inputs()
    """)
    op.execute("""
        CREATE TABLE request_receipt (
            project_id varchar(64),
            principal_id varchar(64),
            operation text,
            request_key varchar(128),
            request_digest text NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
            artifact_rev varchar(64),
            task_id varchar(64),
            status_code smallint NOT NULL,
            issued_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, principal_id, operation, request_key),
            FOREIGN KEY (project_id, principal_id) REFERENCES project_member,
            FOREIGN KEY (project_id, artifact_rev)
                REFERENCES artifact_revision DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY (project_id, task_id)
                REFERENCES task DEFERRABLE INITIALLY DEFERRED,
            CHECK (
                (operation = 'registerArtifact' AND status_code = 201
                    AND artifact_rev IS NOT NULL AND task_id IS NULL)
                OR (operation = 'createAnalysis' AND status_code = 202
                    AND task_id IS NOT NULL AND artifact_rev IS NULL)
            )
        )
    """)
    op.execute("""
        CREATE TABLE outbox_event (
            project_id varchar(64),
            event_id varchar(64),
            type text NOT NULL CHECK (type = 'TaskReady'),
            task_id varchar(64) NOT NULL,
            task_revision bigint NOT NULL CHECK (task_revision = 1),
            occurred_at timestamptz NOT NULL DEFAULT now(),
            cause_id varchar(64) NOT NULL,
            PRIMARY KEY (project_id, event_id),
            UNIQUE (project_id, type, task_id, task_revision),
            FOREIGN KEY (project_id, task_id) REFERENCES task
        )
    """)


def downgrade():
    for table in (
        "outbox_event", "request_receipt", "task_input", "task",
        "artifact_grant", "artifact_revision", "project_member", "project",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION require_task_inputs()")
