"""Support authenticated Cloudinary assets alongside existing database photos."""

from alembic import op


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE report_photos
            ALTER COLUMN content DROP NOT NULL,
            ADD COLUMN cloudinary_cloud_name text,
            ADD COLUMN cloudinary_public_id text,
            ADD CONSTRAINT report_photos_storage_check CHECK (
                (content IS NOT NULL AND cloudinary_cloud_name IS NULL AND cloudinary_public_id IS NULL)
                OR (
                    content IS NULL AND cloudinary_cloud_name IS NOT NULL AND cloudinary_public_id IS NOT NULL
                    AND cloudinary_cloud_name ~ '^[A-Za-z0-9_-]+$'
                    AND cloudinary_public_id ~ '^urbanmind-report-[0-9a-f]{64}$'
                )
            ),
            ADD CONSTRAINT report_photos_cloudinary_asset_key UNIQUE (cloudinary_cloud_name, cloudinary_public_id)
    """)


def downgrade() -> None:
    # The first statement refuses to discard references to photos stored outside PostgreSQL.
    op.execute("""
        ALTER TABLE report_photos
            ALTER COLUMN content SET NOT NULL,
            DROP CONSTRAINT report_photos_storage_check,
            DROP CONSTRAINT report_photos_cloudinary_asset_key,
            DROP COLUMN cloudinary_public_id,
            DROP COLUMN cloudinary_cloud_name
    """)
