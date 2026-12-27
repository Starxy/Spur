"""Keep a separate checksum for the original authorization used by an inquiry."""

from alembic import op

revision = "0011_inquiry_mandate"
down_revision = "0010_inquiry_goals"


def upgrade():
    # Existing rows get their first baseline at upgrade. Do not rewrite their
    # mandate, request key, receipts or any original inputs.
    op.execute("""
        ALTER TABLE inquiry ADD COLUMN mandate_sha256 bytea;
        UPDATE inquiry SET mandate_sha256 = sha256(convert_to(mandate::text, 'UTF8'));
        ALTER TABLE inquiry ALTER COLUMN mandate_sha256 SET NOT NULL,
            ADD CHECK (octet_length(mandate_sha256) = 32)
    """)


def downgrade():
    op.execute("ALTER TABLE inquiry DROP COLUMN mandate_sha256")
