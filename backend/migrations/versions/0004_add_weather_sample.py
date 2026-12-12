"""Store a historical weather snapshot and its hourly estimates."""

from alembic import op


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE weather_samples (
            sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            retrieved_at timestamptz NOT NULL,
            provenance jsonb NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE weather_hours (
            sample_sha256 text NOT NULL REFERENCES weather_samples (sha256),
            valid_at timestamptz NOT NULL,
            temperature_c double precision,
            humidity_percent double precision CHECK (humidity_percent BETWEEN 0 AND 100),
            precipitation_mm double precision CHECK (precipitation_mm >= 0),
            PRIMARY KEY (sample_sha256, valid_at)
        )
    """)


def downgrade() -> None:
    op.drop_table("weather_hours")
    op.drop_table("weather_samples")
