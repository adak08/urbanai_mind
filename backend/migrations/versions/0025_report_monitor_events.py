"""Track monitoring delivery on durable verified report review events."""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE report_reviews
            ADD COLUMN monitor_processed_at timestamptz,
            ADD COLUMN monitor_attempted_at timestamptz,
            ADD COLUMN monitor_warning_id uuid REFERENCES early_warnings(id);
        CREATE INDEX report_reviews_pending_monitor ON report_reviews
            (monitor_attempted_at NULLS FIRST, id)
            WHERE decision='verified' AND monitor_processed_at IS NULL;
        ALTER TABLE monitoring_checks DROP CONSTRAINT monitoring_checks_name_check,
            ADD CHECK (name IN ('station_pm25','verified_reports','alert_expiry','report_events'));
    """)


def downgrade():
    op.execute("""
        DELETE FROM monitoring_checks WHERE name='report_events';
        ALTER TABLE monitoring_checks DROP CONSTRAINT monitoring_checks_name_check,
            ADD CHECK (name IN ('station_pm25','verified_reports','alert_expiry'));
        ALTER TABLE report_reviews DROP COLUMN monitor_warning_id,
            DROP COLUMN monitor_processed_at, DROP COLUMN monitor_attempted_at;
    """)
