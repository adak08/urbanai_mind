"""Store private, normalized report photos with their parent reports."""

from alembic import op


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE report_photos (
            report_id uuid PRIMARY KEY REFERENCES citizen_reports (id) ON DELETE CASCADE,
            content bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 2097152),
            sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$')
        )
    """)


def downgrade() -> None:
    op.drop_table("report_photos")
