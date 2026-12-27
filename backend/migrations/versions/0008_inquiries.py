"""An explicitly authorized investigation over the researcher's own material."""

from alembic import op

revision = "0008_inquiries"
down_revision = "0007_study_runs"


def upgrade():
    # Originals share the existing integrity checks and per-version grants. A
    # research document can never fill a typed input slot of a coverage task.
    op.execute("""
        ALTER TABLE artifact_revision DROP CONSTRAINT artifact_revision_kind_check,
            ADD CHECK (kind IN ('expected','predictions','log','research'))
    """)
    op.execute("""
        CREATE TABLE inquiry (
            project_id varchar(64),
            principal_id varchar(64) NOT NULL,
            study_id varchar(64) NOT NULL,
            id varchar(64),
            parent_id varchar(64),
            request_digest char(64) NOT NULL,
            mandate jsonb NOT NULL,
            state text NOT NULL DEFAULT 'running' CHECK (state IN (
                'running','answered','needs_input','stopped','unavailable',
                'unknown','invalid','rejected','withheld'
            )),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, principal_id, study_id, id),
            FOREIGN KEY (project_id, principal_id, study_id) REFERENCES research_space,
            FOREIGN KEY (project_id, principal_id, study_id, parent_id)
                REFERENCES inquiry (project_id, principal_id, study_id, id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX inquiry_active ON inquiry (project_id, principal_id, study_id)
        WHERE state IN ('running','unavailable')
    """)
    op.execute("""
        CREATE TABLE inquiry_source (
            project_id varchar(64),
            inquiry_id varchar(64),
            position integer CHECK (position BETWEEN 1 AND 6),
            rev varchar(64) NOT NULL,
            kind text NOT NULL DEFAULT 'research' CHECK (kind = 'research'),
            PRIMARY KEY (project_id, inquiry_id, position),
            UNIQUE (project_id, inquiry_id, rev),
            FOREIGN KEY (project_id, inquiry_id) REFERENCES inquiry,
            FOREIGN KEY (project_id, rev, kind) REFERENCES artifact_revision (project_id, rev, kind)
        )
    """)
    op.execute("""
        CREATE TABLE inquiry_turn (
            project_id varchar(64),
            inquiry_id varchar(64),
            step integer CHECK (step BETWEEN 1 AND 9),
            operation_id varchar(64) UNIQUE NOT NULL,
            actor varchar(64) NOT NULL,
            status text NOT NULL DEFAULT 'queued' CHECK (status IN (
                'queued','running','done','revise','unavailable','unknown','invalid','rejected','withheld','stopped'
            )),
            answer jsonb,
            observation jsonb,
            receipt jsonb,
            reason text,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz,
            finished_at timestamptz,
            PRIMARY KEY (project_id, inquiry_id, step),
            FOREIGN KEY (project_id, inquiry_id) REFERENCES inquiry,
            CHECK ((status='done') = (answer IS NOT NULL)),
            CHECK (observation IS NULL OR (actor='lead' AND status='done'))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX inquiry_turn_active ON inquiry_turn (project_id, inquiry_id)
        WHERE status IN ('queued','running')
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM inquiry) OR EXISTS (SELECT FROM artifact_revision WHERE kind='research') THEN
                RAISE EXCEPTION 'Cannot discard research materials or inquiries';
            END IF;
        END $$
    """)
    op.drop_table("inquiry_turn")
    op.drop_table("inquiry_source")
    op.drop_table("inquiry")
    op.execute("""
        ALTER TABLE artifact_revision DROP CONSTRAINT artifact_revision_kind_check,
            ADD CHECK (kind IN ('expected','predictions','log'))
    """)
