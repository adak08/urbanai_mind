"""Record authorized retractions without discarding the original warning evidence."""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE early_warnings DROP CONSTRAINT early_warnings_status_check,
        ADD CONSTRAINT early_warnings_status_check CHECK (status IN ('active','expired','recovered','retracted'))
    """)
    op.execute("""
        CREATE TABLE early_warning_reviews (
            alert_id uuid PRIMARY KEY REFERENCES early_warnings(id),
            official_id uuid NOT NULL REFERENCES report_accounts(id),
            reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
            reviewed_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    op.execute("""
        ALTER TABLE early_warnings DROP CONSTRAINT early_warnings_status_check,
        ADD CONSTRAINT early_warnings_status_check CHECK (status IN ('active','expired','recovered'))
    """)
    op.drop_table("early_warning_reviews")
