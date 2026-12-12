"""Add consented GPS pins and device-reported accuracy."""

from alembic import op


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE citizen_reports
            ADD COLUMN location_accuracy_m double precision,
            DROP CONSTRAINT citizen_reports_location_source_check,
            ADD CONSTRAINT citizen_reports_location_source_check
                CHECK (location_source IN ('manual_pin', 'gps')),
            ADD CONSTRAINT citizen_reports_location_accuracy_check CHECK (
                CASE WHEN location_source = 'gps'
                    THEN location_accuracy_m IS NOT NULL AND location_accuracy_m >= 0
                         AND location_accuracy_m < 'Infinity'::double precision
                    ELSE location_accuracy_m IS NULL END
            )
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE citizen_reports
            DROP CONSTRAINT citizen_reports_location_source_check,
            ADD CONSTRAINT citizen_reports_location_source_check CHECK (location_source = 'manual_pin'),
            DROP CONSTRAINT citizen_reports_location_accuracy_check,
            DROP COLUMN location_accuracy_m
    """)
