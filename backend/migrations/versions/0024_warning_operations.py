"""Track warning acknowledgements and the latest scheduled check outcomes."""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE early_warning_reviews ADD COLUMN action text NOT NULL DEFAULT 'retracted'
            CHECK (action IN ('acknowledged', 'retracted'));
        ALTER TABLE early_warning_reviews DROP CONSTRAINT early_warning_reviews_pkey,
            ADD PRIMARY KEY (alert_id, action);
        CREATE TABLE monitoring_checks (
            name text PRIMARY KEY CHECK (name IN ('station_pm25', 'verified_reports', 'alert_expiry')),
            checked_at timestamptz NOT NULL DEFAULT now(),
            status text NOT NULL CHECK (status IN ('ok', 'failed')),
            counts jsonb NOT NULL
        );
    """)


def downgrade():
    op.execute("DELETE FROM early_warning_reviews WHERE action = 'acknowledged'")
    op.execute("""
        ALTER TABLE early_warning_reviews DROP CONSTRAINT early_warning_reviews_pkey,
            DROP COLUMN action, ADD PRIMARY KEY (alert_id);
        DROP TABLE monitoring_checks;
    """)
