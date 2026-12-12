"""Store attributable, versioned pilot facility observations."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE facility_snapshots (
            sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            city_id text NOT NULL REFERENCES geo_boundaries(city_id),
            source_url text NOT NULL,
            source_at timestamptz NOT NULL,
            retrieved_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE critical_facilities (
            snapshot_sha256 text NOT NULL REFERENCES facility_snapshots(sha256),
            osm_type text NOT NULL CHECK (osm_type IN ('node','way','relation')),
            osm_id bigint NOT NULL CHECK (osm_id > 0),
            category text NOT NULL CHECK (category IN ('hospital','clinic','school')),
            name text,
            point geography(Point,4326) NOT NULL,
            PRIMARY KEY(snapshot_sha256, osm_type, osm_id)
        )
    """)
    op.execute("CREATE INDEX critical_facility_point_idx ON critical_facilities USING gist(point)")


def downgrade() -> None:
    op.drop_table("critical_facilities")
    op.drop_table("facility_snapshots")
