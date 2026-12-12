"""Store historical Project Sidewalk snapshots and points."""

from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE sidewalk_samples (
            sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            retrieved_at timestamptz NOT NULL,
            provenance jsonb NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE sidewalk_labels (
            sample_sha256 text NOT NULL REFERENCES sidewalk_samples (sha256),
            label_id bigint NOT NULL CHECK (label_id > 0),
            label_type text NOT NULL,
            label_created_at timestamptz NOT NULL,
            image_capture_month text,
            imagery_provider text,
            source_correct boolean,
            agree_count integer NOT NULL CHECK (agree_count >= 0),
            disagree_count integer NOT NULL CHECK (disagree_count >= 0),
            unsure_count integer NOT NULL CHECK (unsure_count >= 0),
            geom geometry(Point, 4326) NOT NULL CHECK (NOT ST_IsEmpty(geom)),
            PRIMARY KEY (sample_sha256, label_id)
        )
    """)
    op.execute("CREATE INDEX sidewalk_labels_geom_idx ON sidewalk_labels USING gist (geom)")


def downgrade() -> None:
    op.drop_table("sidewalk_labels")
    op.drop_table("sidewalk_samples")
