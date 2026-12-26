"""M1-04: keep the review, its evidence and the single formal delivery together."""

from alembic import op

revision = "0004_acceptance"
down_revision = "0003_diagnosis"


def upgrade():
    # Give existing C1s a stable identity as well. No task is delivered by upgrading.
    op.execute("""
        ALTER TABLE coverage_result
            ADD COLUMN check_id varchar(64) NOT NULL DEFAULT gen_random_uuid()::text,
            ADD UNIQUE (project_id, check_id),
            ADD UNIQUE (project_id, task_id, generation, check_id)
    """)
    op.execute("""
        ALTER TABLE dispatch_intent ADD COLUMN candidate_sha256 bytea,
            ADD CONSTRAINT dispatch_origin UNIQUE (project_id, task_id, generation, operation_id)
    """)
    # Earlier receipts kept the native wire digest, not the extracted JSON digest.
    op.execute("""
        UPDATE dispatch_intent SET candidate_sha256=sha256(convert_to(candidate::text, 'UTF8'))
        WHERE candidate IS NOT NULL
    """)
    op.execute("""
        ALTER TABLE dispatch_intent ADD CONSTRAINT candidate_has_digest
            CHECK ((candidate IS NOT NULL) = (candidate_sha256 IS NOT NULL))
    """)
    op.execute("""
        CREATE TABLE acceptance (
            project_id varchar(64),
            id varchar(64),
            task_id varchar(64) NOT NULL,
            generation bigint NOT NULL,
            task_revision bigint NOT NULL CHECK (task_revision > 0),
            checker text NOT NULL CHECK (checker = 'acceptance/v1'),
            rule_revision text NOT NULL,
            checks jsonb NOT NULL CHECK (jsonb_typeof(checks) = 'object'),
            passed boolean NOT NULL,
            reason text,
            checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, task_id, task_revision),
            UNIQUE (project_id, task_id, generation, id),
            FOREIGN KEY (project_id, task_id, generation) REFERENCES attempt,
            CHECK (passed = (reason IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE agent_judgment (
            project_id varchar(64),
            id varchar(64),
            task_id varchar(64) NOT NULL,
            generation bigint NOT NULL,
            operation_id varchar(64) NOT NULL,
            agent_id text NOT NULL,
            role_revision text NOT NULL,
            executor text NOT NULL,
            model text NOT NULL,
            observed_at timestamptz NOT NULL,
            scope jsonb NOT NULL CHECK (jsonb_typeof(scope) = 'object'),
            diagnosis jsonb NOT NULL CHECK (jsonb_typeof(diagnosis) = 'object'),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, task_id),
            UNIQUE (project_id, task_id, generation, id),
            FOREIGN KEY (project_id, task_id, generation, operation_id)
                REFERENCES dispatch_intent (project_id, task_id, generation, operation_id)
        )
    """)
    op.execute("""
        CREATE TABLE report (
            project_id varchar(64),
            id varchar(64),
            task_id varchar(64) NOT NULL,
            generation bigint NOT NULL,
            check_id varchar(64) NOT NULL,
            acceptance_id varchar(64) NOT NULL,
            judgment_id varchar(64),
            authority jsonb NOT NULL CHECK (jsonb_typeof(authority) = 'object'),
            coverage_sha256 text NOT NULL CHECK (coverage_sha256 ~ '^[a-f0-9]{64}$'),
            delivered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, task_id),
            UNIQUE (project_id, task_id, generation, id),
            FOREIGN KEY (project_id, task_id, generation, check_id)
                REFERENCES coverage_result (project_id, task_id, generation, check_id),
            FOREIGN KEY (project_id, task_id, generation, acceptance_id)
                REFERENCES acceptance (project_id, task_id, generation, id),
            FOREIGN KEY (project_id, task_id, generation, judgment_id)
                REFERENCES agent_judgment (project_id, task_id, generation, id)
        )
    """)
    op.execute("""
        ALTER TABLE task DROP CONSTRAINT task_state_check,
            ADD COLUMN report_id varchar(64),
            ADD CONSTRAINT task_formal_result FOREIGN KEY (project_id, id, generation, report_id)
                REFERENCES report (project_id, task_id, generation, id),
            ADD CONSTRAINT task_state_check CHECK (
                state IN ('Ready', 'Active', 'Blocked', 'Waiting', 'Closed', 'Reconcile',
                          'Review', 'Delivered')
                AND (state IN ('Ready', 'Blocked') OR generation > 0)
                AND (state IN ('Blocked', 'Waiting', 'Reconcile')) = (waiting_for IS NOT NULL)
                AND (state = 'Closed') = (input_error IS NOT NULL)
                AND (state = 'Delivered') = (report_id IS NOT NULL)
            )
    """)
    op.execute("""
        ALTER TABLE outbox_event DROP CONSTRAINT outbox_event_type_check,
            ADD CONSTRAINT outbox_event_type_check CHECK (type IN ('TaskReady', 'TaskDelivered'))
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_delivery ON outbox_event (project_id, task_id)
        WHERE type='TaskDelivered'
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM acceptance) OR EXISTS (SELECT FROM agent_judgment) THEN
                RAISE EXCEPTION 'Cannot discard existing acceptance or formal reports';
            END IF;
        END $$
    """)
    op.execute("DROP INDEX one_delivery")
    op.execute("""
        ALTER TABLE outbox_event DROP CONSTRAINT outbox_event_type_check,
            ADD CONSTRAINT outbox_event_type_check CHECK (type = 'TaskReady')
    """)
    op.execute("""
        ALTER TABLE task DROP CONSTRAINT task_state_check,
            DROP COLUMN report_id,
            ADD CONSTRAINT task_state_check CHECK (
                state IN ('Ready', 'Active', 'Blocked', 'Waiting', 'Closed', 'Reconcile', 'Review')
                AND (state IN ('Ready', 'Blocked') OR generation > 0)
                AND (state IN ('Blocked', 'Waiting', 'Reconcile')) = (waiting_for IS NOT NULL)
                AND (state = 'Closed') = (input_error IS NOT NULL)
            )
    """)
    op.drop_table("report")
    op.drop_table("agent_judgment")
    op.drop_table("acceptance")
    op.execute("ALTER TABLE dispatch_intent DROP CONSTRAINT dispatch_origin, DROP COLUMN candidate_sha256")
    op.execute("ALTER TABLE coverage_result DROP COLUMN check_id")
