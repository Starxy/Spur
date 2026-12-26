"""M1-03: bounded data-role grants and a single durable send per task."""

from alembic import op

revision = "0003_diagnosis"
down_revision = "0002_coverage"


def upgrade():
    op.execute("""
        ALTER TABLE task DROP CONSTRAINT task_state_check,
            ADD CONSTRAINT task_state_check CHECK (
                state IN ('Ready', 'Active', 'Blocked', 'Waiting', 'Closed', 'Reconcile', 'Review')
                AND (state IN ('Ready', 'Blocked') OR generation > 0)
                AND (state IN ('Blocked', 'Waiting', 'Reconcile')) = (waiting_for IS NOT NULL)
                AND (state = 'Closed') = (input_error IS NOT NULL)
            )
    """)
    op.execute("""
        CREATE TABLE diagnosis_grant (
            project_id varchar(64),
            task_id varchar(64),
            granted_by varchar(64) NOT NULL,
            agent_id text NOT NULL,
            role_revision text NOT NULL,
            executor text NOT NULL,
            authority jsonb NOT NULL,
            first_line integer NOT NULL CHECK (first_line > 0),
            last_line integer NOT NULL CHECK (last_line >= first_line),
            valid_until timestamptz NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            PRIMARY KEY (project_id, task_id),
            FOREIGN KEY (project_id, task_id) REFERENCES coverage_result,
            FOREIGN KEY (project_id, granted_by) REFERENCES project_member
        )
    """)
    op.execute("""
        CREATE TABLE dispatch_intent (
            project_id varchar(64),
            task_id varchar(64),
            generation bigint NOT NULL,
            task_revision bigint NOT NULL,
            operation_id varchar(64) NOT NULL UNIQUE,
            agent_id text NOT NULL,
            role_revision text NOT NULL,
            schema_revision text NOT NULL CHECK (schema_revision = 'diagnosis/v1'),
            capabilities jsonb NOT NULL,
            authority jsonb NOT NULL,
            packet_sha256 text NOT NULL,
            scope jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            send_before timestamptz NOT NULL,
            sent_at timestamptz,
            observed_at timestamptz,
            status text NOT NULL CHECK (status IN (
                'pending', 'in_flight', 'unknown', 'rejected', 'invalid', 'withheld', 'candidate'
            )),
            reason text,
            requests smallint CHECK (requests BETWEEN 0 AND 1),
            native jsonb,
            candidate jsonb,
            CHECK ((status='candidate') = (candidate IS NOT NULL)),
            PRIMARY KEY (project_id, task_id),
            FOREIGN KEY (project_id, task_id) REFERENCES diagnosis_grant,
            FOREIGN KEY (project_id, task_id, generation) REFERENCES attempt
        )
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM diagnosis_grant)
                OR EXISTS (SELECT FROM task WHERE waiting_for LIKE 'diagnosis_%') THEN
                RAISE EXCEPTION 'Cannot discard existing diagnosis state';
            END IF;
        END $$
    """)
    op.drop_table("dispatch_intent")
    op.drop_table("diagnosis_grant")
    op.execute("""
        ALTER TABLE task DROP CONSTRAINT task_state_check,
            ADD CONSTRAINT task_state_check CHECK (
                state IN ('Ready', 'Active', 'Blocked', 'Waiting', 'Closed')
                AND (state IN ('Ready', 'Blocked') OR generation > 0)
                AND (state IN ('Blocked', 'Waiting')) = (waiting_for IS NOT NULL)
                AND (state = 'Closed') = (input_error IS NOT NULL)
            )
    """)
