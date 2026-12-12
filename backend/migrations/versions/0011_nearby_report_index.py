"""Index active categorized report pins for nearby-report review."""

from alembic import op


revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX citizen_reports_nearby_idx ON citizen_reports USING gist (CAST(geom AS geography))
        WHERE geom IS NOT NULL AND category <> 'other'
            AND status = 'submitted' AND verification_status <> 'rejected'
    """)


def downgrade() -> None:
    op.drop_index("citizen_reports_nearby_idx", table_name="citizen_reports")
