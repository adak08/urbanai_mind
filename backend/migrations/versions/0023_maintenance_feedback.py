"""Record private maintenance feedback against a specific closure event."""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE maintenance_feedback (
            id uuid PRIMARY KEY,
            report_id uuid NOT NULL REFERENCES citizen_reports(id),
            task_id uuid NOT NULL,
            closure_version integer NOT NULL,
            submitted_by uuid NOT NULL REFERENCES report_accounts(id),
            outcome text NOT NULL CHECK (outcome IN ('resolved', 'still_present')),
            note text NOT NULL CHECK (length(note) BETWEEN 1 AND 500),
            submitted_at timestamptz NOT NULL DEFAULT now(),
            decision text CHECK (decision IN ('reviewed', 'reopened')),
            reviewer_id uuid REFERENCES report_accounts(id),
            review_note text CHECK (length(review_note) BETWEEN 1 AND 500),
            reviewed_at timestamptz,
            UNIQUE (report_id, task_id, closure_version),
            FOREIGN KEY (task_id, closure_version) REFERENCES maintenance_events(task_id, version),
            CHECK ((decision IS NULL AND reviewer_id IS NULL AND review_note IS NULL AND reviewed_at IS NULL)
                OR (decision IS NOT NULL AND reviewer_id IS NOT NULL AND review_note IS NOT NULL AND reviewed_at IS NOT NULL))
        )
    """)
    op.execute("CREATE INDEX maintenance_feedback_pending ON maintenance_feedback (submitted_at, id) WHERE decision IS NULL")


def downgrade():
    op.drop_table("maintenance_feedback")
