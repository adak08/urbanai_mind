"""Store canonical incidents and immutable report membership decisions."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE incidents (
            id uuid PRIMARY KEY,
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            category text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        ALTER TABLE citizen_reports
        ADD COLUMN incident_id uuid REFERENCES incidents (id),
        ADD COLUMN incident_version integer NOT NULL DEFAULT 0 CHECK (incident_version >= 0)
    """)
    op.execute("CREATE INDEX citizen_reports_incident_idx ON citizen_reports (incident_id) WHERE incident_id IS NOT NULL")
    op.execute("""
        CREATE TABLE incident_link_events (
            request_id uuid PRIMARY KEY,
            request_sha256 text NOT NULL,
            report_id uuid NOT NULL REFERENCES citizen_reports (id),
            candidate_id uuid REFERENCES citizen_reports (id),
            official_id uuid NOT NULL REFERENCES report_accounts (id),
            action text NOT NULL CHECK (action IN ('link', 'unlink')),
            reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
            previous_incident_id uuid REFERENCES incidents (id),
            previous_candidate_incident_id uuid REFERENCES incidents (id),
            incident_id uuid REFERENCES incidents (id),
            occurred_at timestamptz NOT NULL DEFAULT now(),
            CHECK (
                (action = 'link' AND candidate_id IS NOT NULL AND candidate_id <> report_id AND incident_id IS NOT NULL)
                OR (action = 'unlink' AND candidate_id IS NULL AND previous_incident_id IS NOT NULL AND incident_id IS NULL)
            )
        )
    """)
    op.execute("CREATE INDEX incident_link_events_report_idx ON incident_link_events (report_id, occurred_at DESC)")
    op.execute("CREATE INDEX incident_link_events_candidate_idx ON incident_link_events (candidate_id, occurred_at DESC) WHERE candidate_id IS NOT NULL")


def downgrade() -> None:
    op.drop_table("incident_link_events")
    op.drop_index("citizen_reports_incident_idx", table_name="citizen_reports")
    op.drop_column("citizen_reports", "incident_version")
    op.drop_column("citizen_reports", "incident_id")
    op.drop_table("incidents")
