"""Add official-only report concentration warnings to the shared alert lifecycle."""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE early_warnings
            ALTER COLUMN station_id DROP NOT NULL,
            DROP CONSTRAINT early_warnings_category_check,
            ADD COLUMN cell_id text,
            ADD COLUMN incident_category text,
            ADD CONSTRAINT early_warnings_scope_check CHECK (
                (category='station_pm25_anomaly' AND station_id IS NOT NULL
                 AND cell_id IS NULL AND incident_category IS NULL)
                OR
                (category='verified_report_anomaly' AND station_id IS NULL
                 AND cell_id IS NOT NULL AND incident_category IS NOT NULL)
            )
    """)
    op.execute("""
        CREATE UNIQUE INDEX early_warnings_incident_observation_idx
        ON early_warnings (cell_id, incident_category, occurred_at) WHERE category='verified_report_anomaly'
    """)


def downgrade():
    op.execute("DROP INDEX early_warnings_incident_observation_idx")
    op.execute("""
        ALTER TABLE early_warnings DROP CONSTRAINT early_warnings_scope_check,
            DROP COLUMN cell_id, DROP COLUMN incident_category, ALTER COLUMN station_id SET NOT NULL,
            ADD CONSTRAINT early_warnings_category_check CHECK (category='station_pm25_anomaly')
    """)
