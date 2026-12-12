"""Store audited PM2.5 station snapshots and original concentrations."""

from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE pm25_samples (
            sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            local_day date NOT NULL,
            location_id integer NOT NULL,
            sensor_id integer NOT NULL,
            station_name text NOT NULL,
            geom geometry(Point, 4326) NOT NULL,
            retrieved_at timestamptz NOT NULL,
            archive_url text NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE pm25_readings (
            sample_sha256 text NOT NULL REFERENCES pm25_samples (sha256),
            observed_at timestamptz NOT NULL,
            concentration_ug_m3 numeric NOT NULL CHECK (
                concentration_ug_m3 >= 0 AND concentration_ug_m3 < 'Infinity'::numeric
            ),
            PRIMARY KEY (sample_sha256, observed_at)
        )
    """)


def downgrade() -> None:
    op.drop_table("pm25_readings")
    op.drop_table("pm25_samples")
