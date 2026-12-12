"""Expose scheduled city source refresh status in operational checks."""

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE monitoring_checks DROP CONSTRAINT monitoring_checks_name_check,
        ADD CONSTRAINT monitoring_checks_name_check
        CHECK (name IN ('station_pm25','verified_reports','alert_expiry','report_events','city_source_refresh'))""")


def downgrade():
    op.execute("""DELETE FROM monitoring_checks WHERE name='city_source_refresh';
        ALTER TABLE monitoring_checks DROP CONSTRAINT monitoring_checks_name_check,
        ADD CONSTRAINT monitoring_checks_name_check
        CHECK (name IN ('station_pm25','verified_reports','alert_expiry','report_events'))""")
