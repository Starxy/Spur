"""Keep each study decision and the revisions of its supporting checks together."""

from alembic import op

revision = "0007_study_runs"
down_revision = "0006_study_tasks"


def upgrade():
    op.execute("""
        CREATE TABLE study_run (
            project_id varchar(64),
            principal_id varchar(64) NOT NULL,
            study_id varchar(64) NOT NULL,
            id varchar(64),
            request_digest char(64) NOT NULL,
            protocol text NOT NULL CHECK (protocol = 'short_answers/v1'),
            question text NOT NULL,
            minimum integer NOT NULL CHECK (minimum > 0),
            expected integer NOT NULL CHECK (expected >= minimum),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            state text NOT NULL DEFAULT 'checking' CHECK (
                state IN ('checking', 'needs_input', 'ready', 'reviewing', 'closed')
            ),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            decision jsonb,
            PRIMARY KEY (project_id, id),
            FOREIGN KEY (project_id, principal_id, study_id) REFERENCES research_space,
            CHECK ((state = 'closed') = (decision IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX study_run_open ON study_run (project_id, principal_id, study_id)
        WHERE state <> 'closed'
    """)
    op.execute("""
        CREATE TABLE run_check (
            project_id varchar(64),
            run_id varchar(64),
            position integer CHECK (position BETWEEN 0 AND 3),
            name text NOT NULL,
            version integer CHECK (version > 0),
            task_id varchar(64) NOT NULL,
            result jsonb,
            change jsonb,
            PRIMARY KEY (project_id, run_id, position, version),
            UNIQUE (project_id, task_id),
            FOREIGN KEY (project_id, run_id) REFERENCES study_run,
            FOREIGN KEY (project_id, task_id) REFERENCES task,
            CHECK ((version = 1) = (change IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE run_turn (
            project_id varchar(64),
            run_id varchar(64),
            version integer CHECK (version > 0),
            step integer CHECK (step BETWEEN 1 AND 5),
            operation_id varchar(64) UNIQUE NOT NULL,
            mandate jsonb,
            actor text NOT NULL,
            tool text NOT NULL,
            observation jsonb NOT NULL,
            status text NOT NULL DEFAULT 'queued' CHECK (
                status IN ('queued','running','done','invalid','unknown','rejected','withheld','unavailable','stopped')
            ),
            answer jsonb,
            receipt jsonb,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz,
            finished_at timestamptz,
            PRIMARY KEY (project_id, run_id, version, step),
            FOREIGN KEY (project_id, run_id) REFERENCES study_run,
            CHECK ((step = 1) = (mandate IS NOT NULL)),
            CHECK ((status = 'done') = (answer IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX run_turn_active ON run_turn (project_id, run_id)
        WHERE status IN ('queued', 'running')
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM study_run) THEN
                RAISE EXCEPTION 'Cannot discard study runs and decisions';
            END IF;
        END $$
    """)
    op.drop_table("run_turn")
    op.drop_table("run_check")
    op.drop_table("study_run")
