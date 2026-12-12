"""Add tables for source boundaries and H3 cells."""

from alembic import op


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE geo_boundaries (
            city_id text PRIMARY KEY,
            geom geometry(MultiPolygon, 4326) NOT NULL,
            provenance jsonb NOT NULL,
            CONSTRAINT geo_boundaries_valid_geom CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom))
        )
    """)
    op.execute("""
        CREATE TABLE geo_cells (
            city_id text NOT NULL REFERENCES geo_boundaries (city_id),
            resolution smallint NOT NULL CHECK (resolution IN (8, 9)),
            h3_id text NOT NULL CHECK (h3_id ~ '^[0-9a-f]{15}$'),
            geom geometry(MultiPolygon, 4326) NOT NULL,
            full_geom geometry(Polygon, 4326) NOT NULL,
            is_partial boolean NOT NULL,
            PRIMARY KEY (city_id, resolution, h3_id),
            CONSTRAINT geo_cells_valid_clipped_geom CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
            CONSTRAINT geo_cells_valid_full_geom CHECK (ST_IsValid(full_geom) AND NOT ST_IsEmpty(full_geom))
        )
    """)
    op.execute("CREATE INDEX geo_cells_geom_idx ON geo_cells USING gist (geom)")


def downgrade() -> None:
    op.drop_table("geo_cells")
    op.drop_table("geo_boundaries")
