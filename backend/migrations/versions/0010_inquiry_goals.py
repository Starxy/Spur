"""Separate completion review from work and distinguish terminal outcomes."""

from alembic import op

revision = "0010_inquiry_goals"
down_revision = "0009_agent_turns"


def upgrade():
    op.execute("""
        ALTER TABLE inquiry_turn ADD COLUMN phase text NOT NULL DEFAULT 'work'
            CHECK (phase IN ('work','review'))
    """)
    op.execute("""
        ALTER TABLE inquiry DROP CONSTRAINT inquiry_state_check,
            ADD CONSTRAINT inquiry_state_check CHECK (state IN (
                'running','answered','needs_input','stopped','unavailable',
                'unknown','invalid','rejected','withheld',
                'completed','partial','blocked','stalled','budget_limited'
            ))
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM inquiry WHERE mandate->>'consent' = 'team_goals_v3') THEN
                RAISE EXCEPTION 'Cannot discard inquiry goal reviews';
            END IF;
        END $$;
        ALTER TABLE inquiry_turn DROP COLUMN phase;
        ALTER TABLE inquiry DROP CONSTRAINT inquiry_state_check,
            ADD CONSTRAINT inquiry_state_check CHECK (state IN (
                'running','answered','needs_input','stopped','unavailable',
                'unknown','invalid','rejected','withheld'
            ))
    """)
