"""Retain verified observation averaging periods for anomaly comparisons."""

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE monitoring_pm25 ADD COLUMN averaging_period_minutes integer
               CHECK (averaging_period_minutes BETWEEN 1 AND 1440)""")


def downgrade():
    op.execute("ALTER TABLE monitoring_pm25 DROP COLUMN averaging_period_minutes")
