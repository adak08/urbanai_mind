"""Version reviewed Chandigarh source snapshots and spatial evidence."""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE city_ingestion_sources (
        source_key text PRIMARY KEY, category text NOT NULL, title text NOT NULL,
        publisher text NOT NULL, source_url text NOT NULL, rights text NOT NULL,
        coverage text NOT NULL, observed_on date, refresh_days integer NOT NULL,
        adapter text, active_snapshot uuid, last_checked_at timestamptz, last_status text,
        registered_by uuid REFERENCES report_accounts(id), registered_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE city_ingestion_snapshots (
        id uuid PRIMARY KEY, source_key text NOT NULL REFERENCES city_ingestion_sources(source_key),
        sha256 text NOT NULL, format text NOT NULL, raw bytea NOT NULL, options jsonb NOT NULL,
        retrieved_at timestamptz NOT NULL DEFAULT now(), reviewed_at timestamptz,
        reviewed_by uuid REFERENCES report_accounts(id), review_note text, mapping jsonb,
        UNIQUE(source_key, sha256, format, options), UNIQUE(source_key, id)
    )""")
    op.execute("""ALTER TABLE city_ingestion_sources ADD FOREIGN KEY (source_key, active_snapshot)
        REFERENCES city_ingestion_snapshots(source_key, id)""")
    op.execute("""CREATE TABLE city_profile_records (
        snapshot_id uuid NOT NULL REFERENCES city_ingestion_snapshots(id), external_id text NOT NULL,
        label text NOT NULL, metric text, value numeric, unit text, status text,
        observed_on date, locator text, geom geometry(Geometry,4326),
        PRIMARY KEY(snapshot_id, external_id)
    )""")
    op.execute("CREATE INDEX city_profile_records_geom ON city_profile_records USING gist(geom)")


def downgrade():
    op.drop_table("city_profile_records")
    op.execute("ALTER TABLE city_ingestion_sources DROP COLUMN active_snapshot")
    op.drop_table("city_ingestion_snapshots")
    op.drop_table("city_ingestion_sources")
