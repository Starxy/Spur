"""Local, owner-scoped research boards and one durable reply slot per invited member."""

from alembic import op

revision = "0005_research"
down_revision = "0004_acceptance"


def upgrade():
    op.execute("""
        CREATE TABLE research_space (
            project_id varchar(64),
            principal_id varchar(64),
            id varchar(64),
            revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
            board jsonb NOT NULL CHECK (jsonb_typeof(board)='object'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, principal_id, id),
            FOREIGN KEY (project_id, principal_id) REFERENCES project_member
        )
    """)
    op.execute("""
        CREATE TABLE research_message (
            project_id varchar(64),
            principal_id varchar(64),
            study_id varchar(64),
            id varchar(64),
            body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
            task_id varchar(64),
            adopted jsonb NOT NULL DEFAULT '[]',
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, principal_id, study_id, id),
            FOREIGN KEY (project_id, principal_id, study_id) REFERENCES research_space,
            FOREIGN KEY (project_id, task_id) REFERENCES task
        )
    """)
    op.execute("""
        CREATE INDEX research_timeline
        ON research_message (project_id, principal_id, study_id, created_at DESC)
    """)
    op.execute("""
        CREATE TABLE research_answer (
            project_id varchar(64),
            principal_id varchar(64),
            study_id varchar(64),
            message_id varchar(64),
            agent_id varchar(64),
            agent jsonb NOT NULL,
            operation_id varchar(64) UNIQUE NOT NULL,
            status text NOT NULL DEFAULT 'queued' CHECK (
                status IN ('queued','running','done','unavailable','unknown','invalid','withheld','rejected')
            ),
            answer jsonb,
            receipt jsonb,
            started_at timestamptz,
            finished_at timestamptz,
            PRIMARY KEY (project_id, principal_id, study_id, message_id, agent_id),
            FOREIGN KEY (project_id, principal_id, study_id, message_id) REFERENCES research_message,
            CHECK ((status='done') = (answer IS NOT NULL))
        )
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM research_space) THEN
                RAISE EXCEPTION 'Cannot discard existing research boards or discussions';
            END IF;
        END $$
    """)
    op.drop_table("research_answer")
    op.drop_table("research_message")
    op.drop_table("research_space")
