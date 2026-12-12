"""Store private citizen reports and locally provisioned reporting access."""

from alembic import op


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE report_accounts (
            id uuid PRIMARY KEY,
            role text NOT NULL CHECK (role IN ('citizen', 'official'))
        )
    """)
    op.execute("""
        CREATE TABLE report_access_tokens (
            token_sha256 text PRIMARY KEY CHECK (token_sha256 ~ '^[0-9a-f]{64}$'),
            account_id uuid NOT NULL REFERENCES report_accounts (id),
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE citizen_reports (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES report_accounts (id),
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            description text NOT NULL CHECK (length(trim(description)) BETWEEN 1 AND 2000),
            category text CHECK (category IN (
                'pothole', 'damaged_footpath', 'missing_curb_ramp', 'pedestrian_obstacle',
                'garbage', 'waterlogging', 'broken_streetlight', 'other'
            )),
            submitted_at timestamptz NOT NULL DEFAULT now(),
            observed_at timestamptz CHECK (observed_at <= submitted_at),
            geom geometry(Point, 4326),
            h3_id text CHECK (h3_id ~ '^[0-9a-f]{15}$'),
            location_source text CHECK (location_source = 'manual_pin'),
            status text NOT NULL DEFAULT 'submitted',
            verification_status text NOT NULL DEFAULT 'unverified',
            privacy_status text NOT NULL DEFAULT 'private',
            idempotency_key uuid NOT NULL,
            request_sha256 text NOT NULL CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
            UNIQUE (user_id, idempotency_key),
            CHECK (num_nonnulls(geom, h3_id, location_source) IN (0, 3))
        )
    """)
    op.execute("CREATE INDEX citizen_reports_owner_time_idx ON citizen_reports (user_id, submitted_at DESC, id DESC)")
    op.execute("CREATE INDEX citizen_reports_time_idx ON citizen_reports (submitted_at DESC, id DESC)")


def downgrade() -> None:
    op.drop_table("citizen_reports")
    op.drop_table("report_access_tokens")
    op.drop_table("report_accounts")
