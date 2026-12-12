"""Record official evidence used for incident inspection priority."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE inspection_reviews (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            request_id uuid NOT NULL UNIQUE,
            request_sha256 text NOT NULL,
            report_id uuid NOT NULL REFERENCES citizen_reports (id),
            incident_id uuid REFERENCES incidents (id),
            official_id uuid NOT NULL REFERENCES report_accounts (id),
            severity text NOT NULL CHECK (severity IN ('low', 'moderate', 'high')),
            reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
            facility_status text NOT NULL CHECK (facility_status IN ('unknown', 'identified', 'none_within_500m')),
            facility_name text,
            facility_geom geometry(Point, 4326),
            facility_source text,
            reviewed_at timestamptz NOT NULL DEFAULT now(),
            CHECK (
                (facility_status = 'unknown' AND num_nonnulls(facility_name, facility_geom, facility_source) = 0)
                OR (facility_status = 'identified' AND num_nonnulls(facility_name, facility_geom, facility_source) = 3)
                OR (facility_status = 'none_within_500m' AND facility_source IS NOT NULL
                    AND facility_name IS NULL AND facility_geom IS NULL)
            )
        )
    """)
    op.execute("CREATE INDEX inspection_reviews_report_idx ON inspection_reviews (report_id, id DESC)")


def downgrade() -> None:
    op.drop_table("inspection_reviews")
