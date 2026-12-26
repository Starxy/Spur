"""M1-02: consume ready events, lease attempts and persist coverage facts."""

from alembic import op

revision = "0002_coverage"
down_revision = "0001_intake"


def upgrade():
    op.execute("""
        ALTER TABLE task
            DROP CONSTRAINT task_state_check,
            DROP CONSTRAINT task_revision_check,
            ADD COLUMN generation bigint NOT NULL DEFAULT 0 CHECK (generation >= 0),
            ADD COLUMN waiting_for text,
            ADD COLUMN input_error jsonb,
            ADD CONSTRAINT task_revision_check CHECK (revision > 0),
            ADD CONSTRAINT task_state_check CHECK (
                state IN ('Ready', 'Active', 'Blocked', 'Waiting', 'Closed')
                AND (state IN ('Ready', 'Blocked') OR generation > 0)
                AND (state IN ('Blocked', 'Waiting')) = (waiting_for IS NOT NULL)
                AND (state = 'Closed') = (input_error IS NOT NULL)
            )
    """)
    op.execute("""
        ALTER TABLE outbox_event
            DROP CONSTRAINT outbox_event_task_revision_check,
            ADD CONSTRAINT outbox_event_task_revision_check CHECK (task_revision > 0)
    """)
    op.execute("""
        CREATE TABLE event_consumption (
            project_id varchar(64),
            consumer text,
            event_id varchar(64),
            processed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, consumer, event_id),
            FOREIGN KEY (project_id, event_id) REFERENCES outbox_event
        )
    """)
    op.execute("""
        CREATE TABLE attempt (
            project_id varchar(64),
            task_id varchar(64),
            generation bigint CHECK (generation > 0),
            worker_id text NOT NULL,
            member_revision bigint NOT NULL,
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            lease_until timestamptz NOT NULL,
            ended_at timestamptz,
            outcome text CHECK (outcome IN ('checked', 'expired', 'invalid_input', 'blocked')),
            CHECK ((outcome IS NULL) = (ended_at IS NULL)),
            PRIMARY KEY (project_id, task_id, generation),
            FOREIGN KEY (project_id, task_id) REFERENCES task
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_live_attempt ON attempt (project_id, task_id)
        WHERE ended_at IS NULL
    """)
    op.execute("""
        CREATE TABLE coverage_result (
            project_id varchar(64),
            task_id varchar(64),
            generation bigint NOT NULL,
            facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'object'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, task_id),
            FOREIGN KEY (project_id, task_id, generation) REFERENCES attempt
        )
    """)


def downgrade():
    # An intake-only database cannot represent previously processed events.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM event_consumption) OR EXISTS (SELECT FROM attempt) THEN
                RAISE EXCEPTION 'Cannot downgrade after coverage processing has begun';
            END IF;
        END $$
    """)
    op.drop_table("coverage_result")
    op.drop_table("attempt")
    op.drop_table("event_consumption")
    op.execute("""
        ALTER TABLE outbox_event
            DROP CONSTRAINT outbox_event_task_revision_check,
            ADD CONSTRAINT outbox_event_task_revision_check CHECK (task_revision = 1)
    """)
    op.execute("""
        ALTER TABLE task
            DROP CONSTRAINT task_state_check,
            DROP CONSTRAINT task_revision_check,
            DROP COLUMN generation,
            DROP COLUMN waiting_for,
            DROP COLUMN input_error,
            ADD CONSTRAINT task_state_check CHECK (state = 'Ready'),
            ADD CONSTRAINT task_revision_check CHECK (revision = 1)
    """)
