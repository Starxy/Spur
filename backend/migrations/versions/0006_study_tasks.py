"""Associate new workbench checks with the study that requested them."""

from alembic import op

revision = "0006_study_tasks"
down_revision = "0005_research"


def upgrade():
    # NULL preserves the original project and its existing task URLs.
    op.execute("""
        ALTER TABLE task ADD COLUMN study_id varchar(64),
          ADD FOREIGN KEY (project_id, requested_by, study_id) REFERENCES research_space
    """)
    op.execute("""
        CREATE INDEX task_study_recent ON task
          (project_id, requested_by, study_id, created_at DESC, id DESC)
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM task WHERE study_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot discard existing task study links';
            END IF;
        END $$
    """)
    op.execute("ALTER TABLE task DROP COLUMN study_id")
