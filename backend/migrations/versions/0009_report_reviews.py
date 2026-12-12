"""Audit official decisions while preserving the submitted report."""

from alembic import op


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE citizen_reports ADD CONSTRAINT citizen_reports_verification_status_check
        CHECK (verification_status IN ('unverified', 'needs_information', 'verified', 'rejected'))
    """)
    op.execute("""
        CREATE TABLE report_reviews (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            report_id uuid NOT NULL REFERENCES citizen_reports (id),
            official_id uuid NOT NULL REFERENCES report_accounts (id),
            previous_status text NOT NULL CHECK (previous_status IN ('unverified', 'needs_information')),
            decision text NOT NULL CHECK (decision IN ('needs_information', 'verified', 'rejected')),
            reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
            reviewed_at timestamptz NOT NULL DEFAULT now(),
            CHECK (previous_status <> decision)
        )
    """)
    op.execute("CREATE INDEX report_reviews_report_idx ON report_reviews (report_id, id DESC)")


def downgrade() -> None:
    op.drop_table("report_reviews")
    op.execute("ALTER TABLE citizen_reports DROP CONSTRAINT citizen_reports_verification_status_check")
