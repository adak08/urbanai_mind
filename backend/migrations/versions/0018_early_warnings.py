"""Store observed station samples and verified early-warning investigations."""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE monitoring_pm25 (
            station_id bigint NOT NULL,
            sensor_id bigint NOT NULL,
            observed_at timestamptz NOT NULL,
            retrieved_at timestamptz NOT NULL,
            value double precision NOT NULL CHECK (value >= 0 AND value < 'Infinity'::float8),
            PRIMARY KEY (station_id, sensor_id, observed_at)
        )
    """)
    op.execute("""
        CREATE TABLE early_warnings (
            id uuid PRIMARY KEY,
            investigation_id uuid NOT NULL,
            city_id text NOT NULL REFERENCES geo_boundaries(city_id),
            station_id bigint NOT NULL,
            category text NOT NULL CHECK (category = 'station_pm25_anomaly'),
            occurred_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            status text NOT NULL CHECK (status IN ('active','expired','recovered')),
            evidence jsonb NOT NULL,
            UNIQUE(station_id, category, occurred_at)
        )
    """)
    op.execute("CREATE INDEX early_warnings_status_idx ON early_warnings (status, expires_at)")


def downgrade() -> None:
    op.drop_table("early_warnings")
    op.drop_table("monitoring_pm25")
