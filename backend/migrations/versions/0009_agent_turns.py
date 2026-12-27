"""A member may take several turns and produce their own observations."""

from alembic import op

revision = "0009_agent_turns"
down_revision = "0008_inquiries"


def upgrade():
    op.execute("""
        ALTER TABLE inquiry_turn
            DROP CONSTRAINT inquiry_turn_step_check,
            DROP CONSTRAINT inquiry_turn_check1,
            ADD CONSTRAINT inquiry_turn_step_check CHECK (step BETWEEN 1 AND 48),
            ADD CONSTRAINT inquiry_turn_observed CHECK (observation IS NULL OR status='done')
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM inquiry WHERE mandate->>'protocol' = 'inquiry/v2') THEN
                RAISE EXCEPTION 'Cannot downgrade an agent team investigation';
            END IF;
        END $$;
        ALTER TABLE inquiry_turn
            DROP CONSTRAINT inquiry_turn_step_check,
            DROP CONSTRAINT inquiry_turn_observed,
            ADD CONSTRAINT inquiry_turn_step_check CHECK (step BETWEEN 1 AND 9),
            ADD CONSTRAINT inquiry_turn_check1 CHECK (observation IS NULL OR (actor='lead' AND status='done'))
    """)
